"""Tests for argon2id auth, session cookies, CSRF, rate limits, and CLI bootstrap."""

from __future__ import annotations

import pytest
from fastapi import Request
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.cli import main as cli_main
from containerguard.core.config import Settings
from containerguard.core.errors import AppError
from containerguard.core.security import (
    create_session_token,
    hash_password,
    reject_cookies_on_internal_route,
    verify_password,
    verify_session_token,
)
from containerguard.models.user import User


def test_argon2id_hash_and_verify() -> None:
    hashed = hash_password("correct-horse-battery-staple")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "correct-horse-battery-staple") is True
    assert verify_password(hashed, "wrong-password") is False
    assert verify_password("not-a-valid-hash", "anything") is False


def test_session_token_expiry_and_tamper() -> None:
    from containerguard.core.db import uuid7

    uid = uuid7()
    token, payload = create_session_token(
        user_id=uid,
        username="admin",
        secret="a-very-strong-test-secret-over-32-chars",
        ttl_seconds=60,
        now=1000,
    )
    assert verify_session_token(token, secret="a-very-strong-test-secret-over-32-chars", now=1059)
    assert (
        verify_session_token(token, secret="a-very-strong-test-secret-over-32-chars", now=1060)
        is None
    )
    assert (
        verify_session_token(token + "x", secret="a-very-strong-test-secret-over-32-chars") is None
    )
    assert payload.username == "admin"


@pytest.mark.asyncio
async def test_login_me_csrf_logout_flow(
    app_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user = User(username="admin", password_hash=hash_password("SuperSecurePassword123!"))
    db_session.add(user)
    await db_session.commit()

    # Unauthenticated /me fails
    unauth = await app_client.get("/api/v1/auth/me")
    assert unauth.status_code == 401

    # Login sets httpOnly session + csrf_token cookies
    login_resp = await app_client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "SuperSecurePassword123!"},
    )
    assert login_resp.status_code == 204
    set_cookies = login_resp.headers.get_list("set-cookie")
    session_cookie_hdr = next(c for c in set_cookies if c.startswith("cg_session="))
    csrf_cookie_hdr = next(c for c in set_cookies if c.startswith("csrf_token="))
    assert "HttpOnly" in session_cookie_hdr
    assert "SameSite=strict" in session_cookie_hdr or "SameSite=Strict" in session_cookie_hdr
    assert "HttpOnly" not in csrf_cookie_hdr

    # /me returns admin user
    me_resp = await app_client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "admin"

    # Mutating call without X-CSRF-Token returns 403
    bad_logout = await app_client.post("/api/v1/auth/logout")
    assert bad_logout.status_code == 403

    # Mutating call with wrong X-CSRF-Token returns 403
    wrong_csrf = await app_client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": "forged.token"},
    )
    assert wrong_csrf.status_code == 403

    # Mutating call with matching X-CSRF-Token succeeds
    csrf_val = app_client.cookies.get("csrf_token")
    assert csrf_val is not None
    ok_logout = await app_client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf_val},
    )
    assert ok_logout.status_code == 204

    # Subsequent /me is rejected
    after_logout = await app_client.get("/api/v1/auth/me")
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_public_route_rejects_bearer_service_token(app_client: AsyncClient) -> None:
    response = await app_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer some-hostagent-token"},
    )
    assert response.status_code == 401
    assert "not accepted" in response.json()["detail"]


def test_internal_route_rejects_session_cookie() -> None:
    settings = Settings(env="test")
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/internal/v1/hostagent/heartbeat",
        "headers": [(b"cookie", b"cg_session=forged")],
    }
    req = Request(scope)
    with pytest.raises(AppError) as exc_info:
        reject_cookies_on_internal_route(req, settings)
    assert exc_info.value.status == 401


@pytest.mark.asyncio
async def test_login_rate_limit(app_client: AsyncClient, db_session: AsyncSession) -> None:
    user = User(username="admin", password_hash=hash_password("SuperSecurePassword123!"))
    db_session.add(user)
    await db_session.commit()

    for _ in range(5):
        resp = await app_client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong-password"},
        )
        assert resp.status_code == 401

    limited = await app_client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "SuperSecurePassword123!"},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_cli_bootstrap_admin_rejects_short_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CG_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    rc = cli_main(["bootstrap-admin", "--username", "admin", "--password", "short"])
    assert rc == 1


@pytest.mark.asyncio
async def test_cli_bootstrap_admin_creates_and_updates(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: object,
) -> None:
    from pathlib import Path

    db_file = Path(str(tmp_path)) / "cli_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    from containerguard.core.config import get_settings
    from containerguard.core.db import Base, init_db

    manager = init_db(db_url)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await manager.close()

    monkeypatch.setenv("CG_DATABASE_URL", db_url)
    get_settings.cache_clear()
    try:
        from containerguard.cli import bootstrap_admin

        action1 = await bootstrap_admin("admin", "InitialStrongPassword123")
        action2 = await bootstrap_admin("admin", "UpdatedStrongPassword123")
        assert action1 == "created"
        assert action2 == "updated"

        verify_mgr = init_db(db_url)
        async with verify_mgr.session_factory() as session:
            row = (await session.execute(select(User).where(User.username == "admin"))).scalar_one()
            assert verify_password(row.password_hash, "UpdatedStrongPassword123") is True
        await verify_mgr.close()
    finally:
        get_settings.cache_clear()
