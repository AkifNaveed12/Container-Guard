"""RFC 9457 Problem Details error model and FastAPI exception handlers.

This module handles untrusted HTTP request inputs and ensures internal
tracebacks or secrets are never exposed in error responses.
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = structlog.get_logger(__name__)

PROBLEM_MEDIA_TYPE = "application/problem+json"


class ProblemErrorItem(BaseModel):
    """Structured field-level validation error."""

    loc: list[str]
    msg: str


class ProblemDetail(BaseModel):
    """RFC 9457 problem+json response schema."""

    type: str
    title: str
    status: int
    detail: str
    request_id: str
    errors: list[ProblemErrorItem] | None = None


class AppError(Exception):
    """Application-level error rendered as RFC 9457 problem+json."""

    def __init__(
        self,
        *,
        status: int,
        title: str,
        detail: str,
        error_type: str = "https://containerguard.local/errors/application",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.title = title
        self.detail = detail
        self.error_type = error_type
        self.headers = headers or {}


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    return str(rid) if rid else "unknown"


def _problem_response(
    *,
    request: Request,
    status: int,
    title: str,
    detail: str,
    error_type: str,
    errors: list[ProblemErrorItem] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload = ProblemDetail(
        type=error_type,
        title=title,
        status=status,
        detail=detail,
        request_id=_request_id(request),
        errors=errors,
    )
    return JSONResponse(
        status_code=status,
        content=payload.model_dump(exclude_none=True),
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register RFC 9457 problem+json handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _problem_response(
            request=request,
            status=exc.status,
            title=exc.title,
            detail=exc.detail,
            error_type=exc.error_type,
            headers=exc.headers,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        headers = {k: str(v) for k, v in exc.headers.items()} if exc.headers else None
        return _problem_response(
            request=request,
            status=exc.status_code,
            title=detail,
            detail=detail,
            error_type=f"https://containerguard.local/errors/http-{exc.status_code}",
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        items: list[ProblemErrorItem] = []
        for err in exc.errors():
            loc = [str(part) for part in err.get("loc", ())]
            msg = str(err.get("msg", "Invalid value"))
            items.append(ProblemErrorItem(loc=loc, msg=msg))
        return _problem_response(
            request=request,
            status=422,
            title="Validation failed",
            detail="Request validation failed",
            error_type="https://containerguard.local/errors/validation",
            errors=items,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", request_id=_request_id(request), exc_info=exc)
        return _problem_response(
            request=request,
            status=500,
            title="Internal server error",
            detail="An unexpected error occurred",
            error_type="https://containerguard.local/errors/internal",
        )


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI response metadata helper for RFC 9457 error statuses."""
    return {
        code: {"model": ProblemDetail, "content": {PROBLEM_MEDIA_TYPE: {}}} for code in statuses
    }
