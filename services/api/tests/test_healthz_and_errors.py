"""Tests for /healthz, OpenAPI schema, and RFC 9457 error formatting."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from containerguard.core.config import Settings
from containerguard.core.db import init_db
from containerguard.main import create_app


@pytest.mark.asyncio
async def test_healthz_ok(app_client: AsyncClient) -> None:
    response = await app_client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "api", "db": "ok"}
    assert "x-request-id" in response.headers


@pytest.mark.asyncio
async def test_healthz_unavailable_returns_rfc9457() -> None:
    settings = Settings(
        env="test",
        database_url="postgresql+asyncpg://invalid:invalid@127.0.0.1:1/missing",
        session_secret="test-only-session-secret-minimum-32-chars",
    )
    manager = init_db(settings.database_url)
    app = create_app(settings)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            response = await client.get("/healthz")
    finally:
        await manager.close()

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == 503
    assert body["title"] == "Service unavailable"
    assert "request_id" in body


@pytest.mark.asyncio
async def test_openapi_exposed_at_api_prefix(app_client: AsyncClient) -> None:
    response = await app_client.get("/api/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/auth/login" in schema["paths"]
    assert "/api/v1/auth/me" in schema["paths"]
    assert "/api/v1/auth/logout" in schema["paths"]
    assert "/healthz" in schema["paths"]


@pytest.mark.asyncio
async def test_validation_error_returns_rfc9457(app_client: AsyncClient) -> None:
    response = await app_client.post("/api/v1/auth/login", json={"username": ""})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == 422
    assert body["title"] == "Validation failed"
    assert "request_id" in body
    assert isinstance(body["errors"], list)
