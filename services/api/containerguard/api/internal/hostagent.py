"""Internal hostagent ingest endpoints per docs/06-api-spec.md §4.

All endpoints require a host-bound Bearer token and enforce a 1 MiB body limit,
50 req/s per-host rate limit, and ±5 min observed_at skew check.
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.core.config import Settings, get_settings
from containerguard.core.db import get_db_session
from containerguard.core.errors import AppError, ProblemErrorItem, problem_responses
from containerguard.core.security import enforce_ingest_body_limit, require_host_agent
from containerguard.ingest.schemas import (
    EventsBatchRequest,
    EventsBatchResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    SnapshotBatchRequest,
    SnapshotBatchResponse,
)
from containerguard.ingest.service import ingest_events, ingest_snapshot, record_heartbeat
from containerguard.models.inventory import Host

router = APIRouter(prefix="/hostagent", tags=["internal-hostagent"])


def _parse_json_model[T: BaseModel](raw_body: bytes, model_cls: type[T]) -> T:
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise AppError(
            status=400,
            title="Malformed JSON",
            detail="Request body is not valid JSON",
            error_type="https://containerguard.local/errors/bad-request",
        ) from exc

    try:
        return model_cls.model_validate(parsed)
    except ValidationError as exc:
        items = [
            ProblemErrorItem(
                loc=["body", *(str(part) for part in err.get("loc", ()))],
                msg=str(err.get("msg", "Invalid value")),
            )
            for err in exc.errors()
        ]
        # Re-raise as RequestValidationError-equivalent 422 via AppError
        detail = "; ".join(f"{'.'.join(i.loc)}: {i.msg}" for i in items[:5]) or "Validation failed"
        raise AppError(
            status=422,
            title="Validation failed",
            detail=detail,
            error_type="https://containerguard.local/errors/validation",
        ) from exc


@router.post(
    "/heartbeat",
    response_model=HeartbeatResponse,
    responses=problem_responses(400, 401, 413, 422, 429),
)
async def hostagent_heartbeat(
    raw_body: Annotated[bytes, Depends(enforce_ingest_body_limit)],
    host: Annotated[Host, Depends(require_host_agent)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> HeartbeatResponse:
    """Receive hostagent liveness heartbeat and buffer telemetry."""
    payload = _parse_json_model(raw_body, HeartbeatRequest)
    return await record_heartbeat(
        db,
        host=host,
        payload=payload,
        max_skew_seconds=settings.ingest_clock_skew_seconds,
        offline_threshold_seconds=settings.host_offline_after_seconds,
    )


@router.post(
    "/snapshots",
    response_model=SnapshotBatchResponse,
    responses=problem_responses(400, 401, 413, 422, 429),
)
async def hostagent_snapshots(
    raw_body: Annotated[bytes, Depends(enforce_ingest_body_limit)],
    host: Annotated[Host, Depends(require_host_agent)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> SnapshotBatchResponse:
    """Ingest full or partial container/image inventory snapshot."""
    payload = _parse_json_model(raw_body, SnapshotBatchRequest)
    return await ingest_snapshot(
        db,
        host=host,
        payload=payload,
        max_skew_seconds=settings.ingest_clock_skew_seconds,
    )


@router.post(
    "/events",
    response_model=EventsBatchResponse,
    responses=problem_responses(400, 401, 413, 422, 429),
)
async def hostagent_events(
    raw_body: Annotated[bytes, Depends(enforce_ingest_body_limit)],
    host: Annotated[Host, Depends(require_host_agent)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> EventsBatchResponse:
    """Ingest a batch of up to 500 normalized Docker daemon events."""
    payload = _parse_json_model(raw_body, EventsBatchRequest)
    return await ingest_events(
        db,
        host=host,
        payload=payload,
        max_skew_seconds=settings.ingest_clock_skew_seconds,
    )
