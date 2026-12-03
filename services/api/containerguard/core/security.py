"""Authentication, session cookies, CSRF protection, and login rate limiting.

This module handles untrusted credentials, cookies, and HTTP headers from
clients and enforces public vs. internal route identity separation.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.core.config import Settings, get_settings
from containerguard.core.db import get_db_session
from containerguard.core.errors import AppError
from containerguard.models.inventory import Host
from containerguard.models.user import User

_PASSWORD_HASHER = PasswordHasher()
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def hash_password(password: str) -> str:
    """Hash a plaintext password using argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against an argon2id hash."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


@dataclass(frozen=True, slots=True)
class SessionPayload:
    """Decoded and verified admin session payload."""

    user_id: UUID
    username: str
    session_id: str
    expires_at: int


def create_session_token(
    *,
    user_id: UUID,
    username: str,
    secret: str,
    ttl_seconds: int,
    now: int | None = None,
) -> tuple[str, SessionPayload]:
    """Create an HMAC-SHA256 signed session token and return its payload."""
    issued_at = int(time.time()) if now is None else now
    expires_at = issued_at + ttl_seconds
    session_id = secrets.token_urlsafe(18)
    body = {
        "uid": str(user_id),
        "usr": username,
        "sid": session_id,
        "iat": issued_at,
        "exp": expires_at,
    }
    raw_body = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded_body = _b64url_encode(raw_body)
    sig = hmac.new(secret.encode("utf-8"), encoded_body.encode("ascii"), hashlib.sha256).digest()
    token = f"{encoded_body}.{_b64url_encode(sig)}"
    return token, SessionPayload(
        user_id=user_id,
        username=username,
        session_id=session_id,
        expires_at=expires_at,
    )


def verify_session_token(
    token: str,
    *,
    secret: str,
    now: int | None = None,
) -> SessionPayload | None:
    """Verify an HMAC-SHA256 session token and check expiration."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    encoded_body, encoded_sig = parts

    expected_sig = hmac.new(
        secret.encode("utf-8"),
        encoded_body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        provided_sig = _b64url_decode(encoded_sig)
    except ValueError:
        return None

    if not hmac.compare_digest(expected_sig, provided_sig):
        return None

    try:
        parsed = json.loads(_b64url_decode(encoded_body).decode("utf-8"))
        user_id = UUID(str(parsed["uid"]))
        username = str(parsed["usr"])
        session_id = str(parsed["sid"])
        expires_at = int(parsed["exp"])
    except (ValueError, KeyError, TypeError):
        return None

    current_time = int(time.time()) if now is None else now
    if expires_at <= current_time:
        return None

    return SessionPayload(
        user_id=user_id,
        username=username,
        session_id=session_id,
        expires_at=expires_at,
    )


def create_csrf_token(*, session_id: str, secret: str) -> str:
    """Mint a double-submit CSRF token HMAC-bound to the session ID."""
    nonce = secrets.token_urlsafe(16)
    msg = f"{session_id}:{nonce}".encode()
    mac = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest()
    return f"{nonce}.{_b64url_encode(mac)}"


def verify_csrf_token(
    *,
    cookie_token: str | None,
    header_token: str | None,
    session_id: str,
    secret: str,
) -> bool:
    """Verify double-submit CSRF token matches both header and session HMAC."""
    if not cookie_token or not header_token:
        return False
    if not hmac.compare_digest(cookie_token, header_token):
        return False
    if "." not in cookie_token:
        return False
    nonce, encoded_mac = cookie_token.split(".", 1)
    msg = f"{session_id}:{nonce}".encode()
    expected_mac = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest()
    try:
        provided_mac = _b64url_decode(encoded_mac)
    except ValueError:
        return False
    return hmac.compare_digest(expected_mac, provided_mac)


class LoginRateLimiter:
    """In-memory sliding-window rate limiter for failed login attempts."""

    def __init__(self, *, max_attempts: int = 5, window_seconds: int = 60) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._attempts[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def check_allowed(self, key: str, now: float | None = None) -> int | None:
        """Return None if allowed, else retry-after seconds."""
        current = time.monotonic() if now is None else now
        bucket = self._prune(key, current)
        if len(bucket) >= self.max_attempts:
            retry_after = max(1, int(self.window_seconds - (current - bucket[0])) + 1)
            return retry_after
        return None

    def record_failure(self, key: str, now: float | None = None) -> None:
        """Record a failed login attempt for the given key."""
        current = time.monotonic() if now is None else now
        bucket = self._prune(key, current)
        bucket.append(current)

    def reset(self, key: str) -> None:
        """Clear failed attempts for the given key after successful login."""
        self._attempts.pop(key, None)


_login_rate_limiter: LoginRateLimiter | None = None


def get_login_rate_limiter(
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginRateLimiter:
    """Return process-wide login rate limiter configured from settings."""
    global _login_rate_limiter
    if (
        _login_rate_limiter is None
        or _login_rate_limiter.max_attempts != settings.login_rate_limit_max_attempts
        or _login_rate_limiter.window_seconds != settings.login_rate_limit_window_seconds
    ):
        _login_rate_limiter = LoginRateLimiter(
            max_attempts=settings.login_rate_limit_max_attempts,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
    return _login_rate_limiter


def reject_service_tokens_on_public_route(request: Request) -> None:
    """Reject Bearer service tokens on public /api/v1 endpoints."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raise AppError(
            status=401,
            title="Invalid authentication scheme",
            detail="Service bearer tokens are not accepted on public endpoints",
            error_type="https://containerguard.local/errors/auth-scheme",
        )


def reject_cookies_on_internal_route(request: Request, settings: Settings) -> None:
    """Reject browser session cookies on /internal/v1 service endpoints."""
    if settings.session_cookie_name in request.cookies:
        raise AppError(
            status=401,
            title="Invalid authentication scheme",
            detail="Session cookies are not accepted on internal service endpoints",
            error_type="https://containerguard.local/errors/auth-scheme",
        )


@dataclass(frozen=True, slots=True)
class AuthenticatedAdmin:
    """Authenticated administrator identity bound to the current request."""

    user: User
    session: SessionPayload


async def require_admin_session(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthenticatedAdmin:
    """Authenticate an admin user via session cookie and enforce CSRF on mutations."""
    reject_service_tokens_on_public_route(request)

    raw_session = request.cookies.get(settings.session_cookie_name)
    if not raw_session:
        raise AppError(
            status=401,
            title="Authentication required",
            detail="Missing or invalid session cookie",
            error_type="https://containerguard.local/errors/unauthorized",
        )

    session = verify_session_token(raw_session, secret=settings.session_secret)
    if session is None:
        raise AppError(
            status=401,
            title="Authentication required",
            detail="Session expired or invalid",
            error_type="https://containerguard.local/errors/unauthorized",
        )

    if request.method.upper() not in _SAFE_METHODS:
        csrf_cookie = request.cookies.get(settings.csrf_cookie_name)
        csrf_header = request.headers.get("x-csrf-token")
        if not verify_csrf_token(
            cookie_token=csrf_cookie,
            header_token=csrf_header,
            session_id=session.session_id,
            secret=settings.session_secret,
        ):
            raise AppError(
                status=403,
                title="CSRF validation failed",
                detail="Missing or invalid X-CSRF-Token header",
                error_type="https://containerguard.local/errors/csrf",
            )

    result = await db.execute(select(User).where(User.id == session.user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AppError(
            status=401,
            title="Authentication required",
            detail="Account no longer exists",
            error_type="https://containerguard.local/errors/unauthorized",
        )

    return AuthenticatedAdmin(user=user, session=session)


def generate_host_token() -> tuple[str, str, str]:
    """Generate a host-agent bearer token and return (raw_token, prefix, argon2_hash)."""
    prefix = f"cgh_{secrets.token_hex(6)}"
    secret_part = secrets.token_urlsafe(32)
    raw_token = f"{prefix}.{secret_part}"
    return raw_token, prefix, hash_password(raw_token)


def extract_token_prefix(raw_token: str) -> str | None:
    """Extract the lookup prefix from a structured host token."""
    if "." not in raw_token:
        return None
    prefix, _ = raw_token.split(".", 1)
    if not prefix or len(prefix) > 32:
        return None
    return prefix


class HostRateLimiter:
    """Sliding 1-second rate limiter per host_id for /internal/v1 ingest endpoints."""

    def __init__(self, *, max_per_second: int = 50) -> None:
        self.max_per_second = max_per_second
        self._hits: dict[UUID, deque[float]] = defaultdict(deque)

    def check_and_record(self, host_id: UUID, now: float | None = None) -> int | None:
        """Return Retry-After seconds if rate-limited, else record hit and return None."""
        current = time.monotonic() if now is None else now
        bucket = self._hits[host_id]
        cutoff = current - 1.0
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_per_second:
            return 1
        bucket.append(current)
        return None


_host_rate_limiter: HostRateLimiter | None = None


def get_host_rate_limiter(
    settings: Annotated[Settings, Depends(get_settings)],
) -> HostRateLimiter:
    """Return process-wide host-agent ingest rate limiter."""
    global _host_rate_limiter
    if (
        _host_rate_limiter is None
        or _host_rate_limiter.max_per_second != settings.ingest_rate_limit_per_sec
    ):
        _host_rate_limiter = HostRateLimiter(max_per_second=settings.ingest_rate_limit_per_sec)
    return _host_rate_limiter


async def enforce_ingest_body_limit(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> bytes:
    """Read and bound raw request body to ingest_max_body_bytes (413 on overflow)."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError as exc:
            raise AppError(
                status=400,
                title="Invalid Content-Length",
                detail="Malformed Content-Length header",
                error_type="https://containerguard.local/errors/bad-request",
            ) from exc
        if declared > settings.ingest_max_body_bytes:
            raise AppError(
                status=413,
                title="Payload too large",
                detail=f"Request body exceeds {settings.ingest_max_body_bytes} bytes",
                error_type="https://containerguard.local/errors/payload-too-large",
            )

    body = await request.body()
    if len(body) > settings.ingest_max_body_bytes:
        raise AppError(
            status=413,
            title="Payload too large",
            detail=f"Request body exceeds {settings.ingest_max_body_bytes} bytes",
            error_type="https://containerguard.local/errors/payload-too-large",
        )
    return body


async def require_host_agent(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    rate_limiter: Annotated[HostRateLimiter, Depends(get_host_rate_limiter)],
) -> Host:
    """Authenticate cg-hostagent via Bearer token bound to host_id; reject cookies."""
    reject_cookies_on_internal_route(request, settings)

    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise AppError(
            status=401,
            title="Authentication required",
            detail="Missing Bearer service token",
            error_type="https://containerguard.local/errors/unauthorized",
        )

    raw_token = auth_header[7:].strip()
    if not raw_token:
        raise AppError(
            status=401,
            title="Authentication required",
            detail="Empty Bearer service token",
            error_type="https://containerguard.local/errors/unauthorized",
        )

    prefix = extract_token_prefix(raw_token)
    if prefix is not None:
        candidates = (
            (await db.execute(select(Host).where(Host.token_prefix == prefix))).scalars().all()
        )
    else:
        candidates = (
            (await db.execute(select(Host).where(Host.token_prefix.is_(None)))).scalars().all()
        )

    matched_host: Host | None = None
    for candidate in candidates:
        if verify_password(candidate.token_hash, raw_token):
            matched_host = candidate
            break

    if matched_host is None:
        raise AppError(
            status=401,
            title="Invalid service token",
            detail="Host agent token is invalid",
            error_type="https://containerguard.local/errors/unauthorized",
        )

    retry_after = rate_limiter.check_and_record(matched_host.id)
    if retry_after is not None:
        raise AppError(
            status=429,
            title="Rate limited",
            detail="Host ingest rate limit exceeded",
            error_type="https://containerguard.local/errors/rate-limited",
            headers={"Retry-After": str(retry_after)},
        )

    return matched_host
