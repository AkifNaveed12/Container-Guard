"""Pytest fixtures for ContainerGuard API unit and security tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.core.config import Settings
from containerguard.core.db import Base, get_db_manager, init_db
from containerguard.core.security import _login_rate_limiter
from containerguard.main import create_app


@pytest.fixture
async def test_settings() -> Settings:
    """Return isolated test settings using in-memory SQLite."""
    return Settings(
        env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        session_secret="test-only-session-secret-minimum-32-chars",
        cookie_secure=False,
        login_rate_limit_max_attempts=5,
        login_rate_limit_window_seconds=60,
    )


@pytest.fixture
async def app_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Create FastAPI test app with fresh in-memory schema and AsyncClient."""
    import containerguard.core.security as sec_mod

    sec_mod._login_rate_limiter = None
    sec_mod._host_rate_limiter = None

    manager = init_db(test_settings.database_url)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app(test_settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    await manager.close()
    _ = _login_rate_limiter


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession connected to the active test DatabaseManager."""
    manager = get_db_manager()
    async with manager.session_factory() as session:
        yield session
