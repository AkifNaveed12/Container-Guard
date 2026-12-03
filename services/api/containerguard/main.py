"""FastAPI application entrypoint for ContainerGuard API."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from pydantic import BaseModel
from sqlalchemy import text

from containerguard.api.internal.router import api_internal_router
from containerguard.api.v1.router import api_v1_router
from containerguard.core.config import Settings, get_settings
from containerguard.core.db import get_db_manager, init_db, uuid7
from containerguard.core.errors import AppError, problem_responses, register_exception_handlers
from containerguard.core.logging import configure_logging

logger = structlog.get_logger(__name__)


class HealthResponse(BaseModel):
    """Service health response payload."""

    status: str
    service: str
    db: str


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level)
        settings.validate_runtime()
        manager = init_db(settings.database_url)
        logger.info("api_startup", env=settings.env)
        try:
            yield
        finally:
            await manager.close()
            logger.info("api_shutdown")

    app = FastAPI(
        title="ContainerGuard API",
        version="0.1.0",
        openapi_url="/api/openapi.json",
        docs_url="/api/docs" if settings.env == "dev" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings_override

    @app.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = str(uuid7())
        request.state.request_id = req_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router)
    app.include_router(api_internal_router)

    @app.get(
        "/healthz",
        response_model=HealthResponse,
        tags=["health"],
        responses=problem_responses(503),
    )
    async def healthz() -> HealthResponse:
        """Liveness and database connectivity check."""
        try:
            manager = get_db_manager()
            async with manager.session_factory() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:
            raise AppError(
                status=503,
                title="Service unavailable",
                detail="Database connectivity check failed",
                error_type="https://containerguard.local/errors/unavailable",
            ) from exc
        return HealthResponse(status="ok", service="api", db="ok")

    return app


app = create_app()
