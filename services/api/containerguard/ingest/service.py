"""Ingest service for hostagent heartbeats, snapshots, and Docker events.

This module handles untrusted telemetry payloads, enforces clock skew bounds,
applies redaction before persistence, and performs idempotent inventory/evidence
upserts.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.core.errors import AppError
from containerguard.core.redaction import redact_payload
from containerguard.ingest.schemas import (
    EventsBatchRequest,
    EventsBatchResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    NormalizedContainer,
    NormalizedImage,
    SnapshotBatchRequest,
    SnapshotBatchResponse,
    validate_timestamps_skew,
)
from containerguard.inventory.identity import image_repo_from_ref, resolve_workload_identity
from containerguard.models.evidence import Evidence
from containerguard.models.inventory import ContainerInstance, Host, Image, Workload


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for SHA-256 content hashing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def sha256_hex(data: Any) -> str:
    """Compute SHA-256 hex digest of canonicalized JSON data."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


async def next_evidence_display_id(db: AsyncSession) -> str:
    """Allocate the next human-friendly EVD-n display ID."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        seq_val = (await db.execute(text("SELECT nextval('evidence_display_seq')"))).scalar_one()
        return f"EVD-{int(seq_val)}"

    # Fallback for SQLite unit tests (sequences are Postgres-only)
    count_val = (await db.execute(select(func.count()).select_from(Evidence))).scalar_one()
    candidate = int(count_val) + 1
    while (
        await db.execute(select(Evidence.id).where(Evidence.display_id == f"EVD-{candidate}"))
    ).scalar_one_or_none() is not None:
        candidate += 1
    return f"EVD-{candidate}"


def _enforce_skew(
    timestamps: list[datetime],
    *,
    now: datetime,
    max_skew_seconds: int,
) -> None:
    bad = validate_timestamps_skew(timestamps, now=now, max_skew_seconds=max_skew_seconds)
    if bad is not None:
        raise AppError(
            status=422,
            title="Clock skew exceeded",
            detail=f"observed_at {bad.isoformat()} exceeds ±{max_skew_seconds}s skew limit",
            error_type="https://containerguard.local/errors/clock-skew",
        )


async def _upsert_image(
    db: AsyncSession,
    *,
    host_id: UUID,
    digest: str,
    repo_tags: list[str],
    observed_at: datetime,
) -> Image:
    existing = (
        await db.execute(
            select(Image).where(Image.host_id == host_id, Image.digest == digest),
        )
    ).scalar_one_or_none()
    if existing is None:
        image = Image(
            host_id=host_id,
            digest=digest,
            repo_tags=sorted(set(repo_tags)),
            first_seen_at=observed_at,
        )
        db.add(image)
        await db.flush()
        return image

    merged_tags = sorted(set(existing.repo_tags) | set(repo_tags))
    if merged_tags != existing.repo_tags:
        existing.repo_tags = merged_tags
    return existing


async def _upsert_workload(
    db: AsyncSession,
    *,
    host_id: UUID,
    container: NormalizedContainer,
) -> Workload:
    identity = resolve_workload_identity(
        container_name=container.name,
        image_ref=container.image_ref,
        labels=container.labels,
    )
    existing = (
        await db.execute(
            select(Workload).where(
                Workload.host_id == host_id,
                Workload.identity_key == identity.identity_key,
            ),
        )
    ).scalar_one_or_none()
    if existing is None:
        workload = Workload(
            host_id=host_id,
            identity_key=identity.identity_key,
            identity_confidence=identity.identity_confidence,
            display_name=identity.display_name,
            compose_project=identity.compose_project,
            compose_service=identity.compose_service,
        )
        db.add(workload)
        await db.flush()
        return workload

    existing.display_name = identity.display_name
    existing.identity_confidence = identity.identity_confidence
    return existing


def _snapshot_payload_for_storage(container: NormalizedContainer) -> dict[str, Any]:
    raw = container.model_dump(mode="json")
    redacted = redact_payload(raw)
    assert isinstance(redacted, dict)
    return redacted


async def _upsert_container_with_snapshot(
    db: AsyncSession,
    *,
    host_id: UUID,
    container: NormalizedContainer,
    observed_at: datetime,
    received_at: datetime,
) -> tuple[ContainerInstance, bool]:
    """Upsert workload, image, instance, and snapshot evidence (reusing unchanged hash)."""
    image_tags = [container.image_ref] if ":" in container.image_ref else []
    if not image_tags and container.image_ref:
        image_tags = [image_repo_from_ref(container.image_ref)]

    image = await _upsert_image(
        db,
        host_id=host_id,
        digest=container.image_digest,
        repo_tags=image_tags,
        observed_at=observed_at,
    )
    workload = await _upsert_workload(db, host_id=host_id, container=container)

    instance = (
        await db.execute(
            select(ContainerInstance).where(
                ContainerInstance.host_id == host_id,
                ContainerInstance.docker_id == container.docker_id,
            ),
        )
    ).scalar_one_or_none()

    if instance is None:
        instance = ContainerInstance(
            host_id=host_id,
            workload_id=workload.id,
            docker_id=container.docker_id,
            name=container.name,
            image_id=image.id,
            state=container.state,
            created_at_docker=container.created_at,
            first_seen_at=observed_at,
            last_seen_at=observed_at,
            removed_at=None,
            is_disposable=container.is_disposable,
        )
        db.add(instance)
        await db.flush()
    else:
        instance.workload_id = workload.id
        instance.name = container.name
        instance.image_id = image.id
        instance.state = container.state
        instance.last_seen_at = observed_at
        instance.removed_at = None
        instance.is_disposable = container.is_disposable

    storage_payload = _snapshot_payload_for_storage(container)
    payload_hash = sha256_hex(storage_payload)

    existing_evd = (
        await db.execute(
            select(Evidence).where(
                Evidence.source == "hostagent",
                Evidence.payload_sha256 == payload_hash,
                Evidence.host_id == host_id,
            ),
        )
    ).scalar_one_or_none()

    if existing_evd is not None:
        instance.current_snapshot_evidence_id = existing_evd.id
        return instance, False

    display_id = await next_evidence_display_id(db)
    evd = Evidence(
        display_id=display_id,
        host_id=host_id,
        container_instance_id=instance.id,
        kind="snapshot",
        source="hostagent",
        dedup_key=None,
        payload=storage_payload,
        payload_sha256=payload_hash,
        observed_at=observed_at,
        received_at=received_at,
    )
    db.add(evd)
    await db.flush()
    instance.current_snapshot_evidence_id = evd.id

    # STUB(akif-integration): Phase H2 invokes rules.evaluate(snapshot) on new/changed
    # snapshots here using the documented Rule callable interface from docs/07-policy-rules.md.
    return instance, True


async def record_heartbeat(
    db: AsyncSession,
    *,
    host: Host,
    payload: HeartbeatRequest,
    max_skew_seconds: int = 300,
    offline_threshold_seconds: int = 45,
    now_fn: Callable[[], datetime] | None = None,
) -> HeartbeatResponse:
    """Update host liveness metadata and mark host online."""
    now = datetime.now(UTC) if now_fn is None else now_fn()
    if payload.observed_at is not None:
        _enforce_skew([payload.observed_at], now=now, max_skew_seconds=max_skew_seconds)

    host.agent_version = payload.agent_version
    host.docker_version = payload.docker_version
    host.kernel = payload.kernel
    if payload.os_release is not None:
        host.os_release = payload.os_release
    host.buffer_overflow_count = payload.overflow_count
    host.last_heartbeat_at = now
    host.status = "online"
    await db.commit()

    return HeartbeatResponse(
        host_id=host.id,
        server_time=now,
        offline_threshold_seconds=offline_threshold_seconds,
    )


async def ingest_snapshot(
    db: AsyncSession,
    *,
    host: Host,
    payload: SnapshotBatchRequest,
    max_skew_seconds: int = 300,
    now_fn: Callable[[], datetime] | None = None,
) -> SnapshotBatchResponse:
    """Ingest a host container/image inventory snapshot and reconcile removals."""
    now = datetime.now(UTC) if now_fn is None else now_fn()
    _enforce_skew([payload.observed_at], now=now, max_skew_seconds=max_skew_seconds)

    for img in payload.images:
        if isinstance(img, NormalizedImage):
            await _upsert_image(
                db,
                host_id=host.id,
                digest=img.digest,
                repo_tags=img.repo_tags,
                observed_at=payload.observed_at,
            )

    seen_docker_ids: set[str] = set()
    evidence_created = 0
    evidence_reused = 0

    for container in payload.containers:
        seen_docker_ids.add(container.docker_id)
        _, created = await _upsert_container_with_snapshot(
            db,
            host_id=host.id,
            container=container,
            observed_at=payload.observed_at,
            received_at=now,
        )
        if created:
            evidence_created += 1
        else:
            evidence_reused += 1

    containers_removed = 0
    if payload.complete:
        active_instances = (
            (
                await db.execute(
                    select(ContainerInstance).where(
                        ContainerInstance.host_id == host.id,
                        ContainerInstance.removed_at.is_(None),
                    ),
                )
            )
            .scalars()
            .all()
        )
        for inst in active_instances:
            if inst.docker_id not in seen_docker_ids:
                inst.removed_at = payload.observed_at
                containers_removed += 1

    await db.commit()
    return SnapshotBatchResponse(
        snapshot_id=payload.snapshot_id,
        containers_upserted=len(payload.containers),
        containers_removed=containers_removed,
        evidence_created=evidence_created,
        evidence_reused=evidence_reused,
    )


async def ingest_events(
    db: AsyncSession,
    *,
    host: Host,
    payload: EventsBatchRequest,
    max_skew_seconds: int = 300,
    now_fn: Callable[[], datetime] | None = None,
) -> EventsBatchResponse:
    """Ingest a batch of Docker daemon events idempotently on dedup_key."""
    now = datetime.now(UTC) if now_fn is None else now_fn()
    _enforce_skew(
        [ev.observed_at for ev in payload.events],
        now=now,
        max_skew_seconds=max_skew_seconds,
    )

    accepted = 0
    deduplicated = 0
    seen_in_batch: set[str] = set()

    for event in payload.events:
        if event.dedup_key in seen_in_batch:
            deduplicated += 1
            continue

        existing_event = (
            await db.execute(
                select(Evidence.id).where(
                    Evidence.host_id == host.id,
                    Evidence.kind == "docker_event",
                    Evidence.dedup_key == event.dedup_key,
                ),
            )
        ).scalar_one_or_none()
        if existing_event is not None:
            seen_in_batch.add(event.dedup_key)
            deduplicated += 1
            continue

        container_instance_id: UUID | None = None
        if event.snapshot is not None:
            inst, _ = await _upsert_container_with_snapshot(
                db,
                host_id=host.id,
                container=event.snapshot,
                observed_at=event.observed_at,
                received_at=now,
            )
            container_instance_id = inst.id
        else:
            existing_inst = (
                await db.execute(
                    select(ContainerInstance).where(
                        ContainerInstance.host_id == host.id,
                        ContainerInstance.docker_id == event.docker_id,
                    ),
                )
            ).scalar_one_or_none()
            if existing_inst is not None:
                container_instance_id = existing_inst.id
                existing_inst.last_seen_at = event.observed_at
                if event.action == "destroy":
                    existing_inst.removed_at = event.observed_at
                elif event.action == "start":
                    existing_inst.state = "running"
                elif event.action in {"stop", "die"}:
                    existing_inst.state = "exited"
                elif event.action == "pause":
                    existing_inst.state = "paused"
                elif event.action == "unpause":
                    existing_inst.state = "running"

        event_payload = redact_payload(
            {
                "dedup_key": event.dedup_key,
                "action": event.action,
                "docker_id": event.docker_id,
                "observed_at": event.observed_at.isoformat(),
            },
        )
        assert isinstance(event_payload, dict)
        payload_hash = sha256_hex(event_payload)

        # If identical redacted payload hash already exists under source/host, treat as dedup
        hash_dup = (
            await db.execute(
                select(Evidence.id).where(
                    Evidence.source == "hostagent",
                    Evidence.payload_sha256 == payload_hash,
                    Evidence.host_id == host.id,
                ),
            )
        ).scalar_one_or_none()
        if hash_dup is not None:
            seen_in_batch.add(event.dedup_key)
            deduplicated += 1
            continue

        display_id = await next_evidence_display_id(db)
        evd = Evidence(
            display_id=display_id,
            host_id=host.id,
            container_instance_id=container_instance_id,
            kind="docker_event",
            source="hostagent",
            dedup_key=event.dedup_key,
            payload=event_payload,
            payload_sha256=payload_hash,
            observed_at=event.observed_at,
            received_at=now,
        )
        db.add(evd)
        await db.flush()
        seen_in_batch.add(event.dedup_key)
        accepted += 1

    await db.commit()
    return EventsBatchResponse(accepted=accepted, deduplicated=deduplicated)
