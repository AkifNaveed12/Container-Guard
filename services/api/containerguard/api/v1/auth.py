"""Authentication endpoints per docs/06-api-spec.md §2.

Handles untrusted login credentials and session/CSRF cookie issuance.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.core.config import Settings, get_settings
from containerguard.core.db import get_db_session
from containerguard.core.errors import AppError, problem_responses
from containerguard.core.security import (
    AuthenticatedAdmin,
    LoginRateLimiter,
    create_csrf_token,
    create_session_token,
    get_login_rate_limiter,
    reject_service_tokens_on_public_route,
    require_admin_session,
    verify_password,
)
from containerguard.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """Login request body."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class AuthUserResponse(BaseModel):
    """Authenticated user profile response."""

    id: UUID
    username: str


def _client_key(request: Request, username: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{host}:{username.lower()}"


@router.post(
    "/login",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(401, 422, 429),
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    rate_limiter: Annotated[LoginRateLimiter, Depends(get_login_rate_limiter)],
) -> Response:
    """Authenticate admin credentials and set session + CSRF cookies."""
    reject_service_tokens_on_public_route(request)

    rate_key = _client_key(request, payload.username)
    retry_after = rate_limiter.check_allowed(rate_key)
    if retry_after is not None:
        raise AppError(
            status=429,
            title="Too many login attempts",
            detail="Login rate limit exceeded; try again later",
            error_type="https://containerguard.local/errors/rate-limited",
            headers={"Retry-After": str(retry_after)},
        )

    result = await db.execute(select(User).where(User.username == payload.username))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(user.password_hash, payload.password):
        rate_limiter.record_failure(rate_key)
        raise AppError(
            status=401,
            title="Invalid credentials",
            detail="Invalid username or password",
            error_type="https://containerguard.local/errors/invalid-credentials",
        )

    rate_limiter.reset(rate_key)
    user.last_login_at = datetime.now(UTC)
    await db.commit()

    session_token, session_payload = create_session_token(
        user_id=user.id,
        username=user.username,
        secret=settings.session_secret,
        ttl_seconds=settings.session_ttl_seconds,
    )
    csrf_token = create_csrf_token(
        session_id=session_payload.session_id,
        secret=settings.session_secret,
    )

    response.status_code = status.HTTP_204_NO_CONTENT
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=settings.session_ttl_seconds,
        httponly=False,
        samesite="strict",
        secure=settings.cookie_secure,
        path="/",
    )
    return response


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(401, 403),
)
async def logout(
    response: Response,
    _admin: Annotated[AuthenticatedAdmin, Depends(require_admin_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    """Clear admin session and CSRF cookies."""
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path="/",
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        httponly=False,
        samesite="strict",
        secure=settings.cookie_secure,
        path="/",
    )
    return response


@router.get(
    "/me",
    response_model=AuthUserResponse,
    responses=problem_responses(401),
)
async def get_me(
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_session)],
) -> AuthUserResponse:
    """Return the currently authenticated admin user."""
    return AuthUserResponse(id=admin.user.id, username=admin.user.username)
