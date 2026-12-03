"""Pydantic v2 schemas for /internal/v1/hostagent/* ingest endpoints.

This module validates untrusted telemetry payloads sent by host agents,
strips raw environment variable values before model creation, and enforces
timestamp skew bounds (±5 min).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from containerguard.core.redaction import extract_safe_env_keys, is_secret_key, redact_labels

_DOCKER_ID_PATTERN = r"^[0-9a-fA-F]{64}$"


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def is_within_clock_skew(
    observed_at: datetime,
    *,
    now: datetime,
    max_skew_seconds: int,
) -> bool:
    """Check whether observed_at is within ±max_skew_seconds of server UTC time."""
    delta = abs((ensure_utc(observed_at) - ensure_utc(now)).total_seconds())
    return delta <= max_skew_seconds


class ContainerMount(BaseModel):
    """Normalized Docker mount entry."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(max_length=1024)
    destination: str = Field(max_length=1024)
    mode: str = Field(default="", max_length=128)
    rw: bool = True
    type: str = Field(default="bind", max_length=64)


class ContainerPort(BaseModel):
    """Normalized published port mapping."""

    model_config = ConfigDict(extra="forbid")

    container_port: int = Field(ge=1, le=65535)
    protocol: Literal["tcp", "udp", "sctp"] = "tcp"
    host_ip: str = Field(default="", max_length=128)
    host_port: int | None = Field(default=None, ge=1, le=65535)


class NormalizedContainer(BaseModel):
    """Normalized container snapshot contract per docs/02 FR-INV-05."""

    model_config = ConfigDict(extra="forbid")

    docker_id: str = Field(pattern=_DOCKER_ID_PATTERN)
    name: str = Field(min_length=1, max_length=255)
    image_ref: str = Field(min_length=1, max_length=512)
    image_digest: str = Field(min_length=1, max_length=255)
    state: Literal[
        "created",
        "running",
        "paused",
        "restarting",
        "removing",
        "exited",
        "dead",
    ]
    user: str = Field(default="", max_length=128)
    privileged: bool = False
    cap_add: list[str] = Field(default_factory=list, max_length=128)
    cap_drop: list[str] = Field(default_factory=list, max_length=128)
    pid_mode: str = Field(default="", max_length=128)
    network_mode: str = Field(default="bridge", max_length=128)
    ipc_mode: str = Field(default="", max_length=128)
    uts_mode: str = Field(default="", max_length=128)
    userns_mode: str = Field(default="", max_length=128)
    mounts: list[ContainerMount] = Field(default_factory=list, max_length=256)
    ports: list[ContainerPort] = Field(default_factory=list, max_length=256)
    security_opt: list[str] = Field(default_factory=list, max_length=128)
    readonly_rootfs: bool = False
    memory_limit: int = Field(default=0, ge=0)
    nano_cpus: int = Field(default=0, ge=0)
    cpu_quota: int = Field(default=0, ge=0)
    pids_limit: int | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    env_keys: list[str] = Field(default_factory=list, max_length=512)
    created_at: datetime
    started_at: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def sanitize_untrusted_fields(cls, raw: Any) -> Any:
        """Drop any raw env values and redact secret labels before validation."""
        if not isinstance(raw, dict):
            return raw
        data = dict(raw)
        merged_keys: list[str] = []

        existing_keys = data.get("env_keys")
        if isinstance(existing_keys, list):
            for item in existing_keys:
                if isinstance(item, str) and item and not is_secret_key(item):
                    merged_keys.append(item)

        for env_field in ("env", "Env", "env_vars", "environment"):
            if env_field in data:
                merged_keys.extend(extract_safe_env_keys(data.pop(env_field)))

        if merged_keys:
            data["env_keys"] = sorted(set(merged_keys))

        if isinstance(data.get("labels"), dict):
            data["labels"] = redact_labels(
                {str(k): str(v) for k, v in data["labels"].items()},
            )
        return data

    @field_validator("docker_id")
    @classmethod
    def normalize_docker_id(cls, value: str) -> str:
        return value.lower()

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.lstrip("/").strip()
        if not cleaned:
            raise ValueError("Container name cannot be empty")
        return cleaned

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("started_at")
    @classmethod
    def normalize_started_at(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None

    @property
    def is_disposable(self) -> bool:
        """Return True iff containerguard.disposable label is literally 'true'."""
        return self.labels.get("containerguard.disposable") == "true"


class NormalizedImage(BaseModel):
    """Normalized host image entry."""

    model_config = ConfigDict(extra="forbid")

    digest: str = Field(min_length=1, max_length=255)
    repo_tags: list[str] = Field(default_factory=list, max_length=64)


class HeartbeatRequest(BaseModel):
    """POST /internal/v1/hostagent/heartbeat payload."""

    model_config = ConfigDict(extra="forbid")

    agent_version: str = Field(min_length=1, max_length=64)
    docker_version: str = Field(min_length=1, max_length=64)
    kernel: str = Field(min_length=1, max_length=255)
    os_release: str | None = Field(default=None, max_length=255)
    buffer_depth: int = Field(default=0, ge=0)
    overflow_count: int = Field(default=0, ge=0)
    observed_at: datetime | None = None

    @field_validator("observed_at")
    @classmethod
    def normalize_observed_at(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class HeartbeatResponse(BaseModel):
    """Response for hostagent heartbeat."""

    status: Literal["ok"] = "ok"
    host_id: UUID
    server_time: datetime
    offline_threshold_seconds: int = Field(default=45)


class SnapshotBatchRequest(BaseModel):
    """POST /internal/v1/hostagent/snapshots payload."""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(min_length=1, max_length=128)
    observed_at: datetime
    containers: list[NormalizedContainer] = Field(default_factory=list, max_length=2000)
    images: list[NormalizedImage] = Field(default_factory=list, max_length=2000)
    complete: bool = True

    @field_validator("observed_at")
    @classmethod
    def normalize_observed_at(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class SnapshotBatchResponse(BaseModel):
    """Response summarizing snapshot ingestion."""

    snapshot_id: str
    containers_upserted: int
    containers_removed: int
    evidence_created: int
    evidence_reused: int


class DockerEventItem(BaseModel):
    """Single normalized Docker daemon event."""

    model_config = ConfigDict(extra="forbid")

    dedup_key: str = Field(min_length=16, max_length=128)
    observed_at: datetime
    action: Literal[
        "create",
        "start",
        "die",
        "stop",
        "destroy",
        "rename",
        "update",
        "pause",
        "unpause",
    ]
    docker_id: str = Field(pattern=_DOCKER_ID_PATTERN)
    snapshot: NormalizedContainer | None = None

    @field_validator("observed_at")
    @classmethod
    def normalize_observed_at(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("docker_id")
    @classmethod
    def normalize_docker_id(cls, value: str) -> str:
        return value.lower()


class EventsBatchRequest(BaseModel):
    """POST /internal/v1/hostagent/events batch wrapper (max 500 items)."""

    model_config = ConfigDict(extra="forbid")

    events: list[DockerEventItem] = Field(min_length=1, max_length=500)


class EventsBatchResponse(BaseModel):
    """Response summarizing event batch ingestion."""

    accepted: int
    deduplicated: int


def validate_timestamps_skew(
    timestamps: list[datetime],
    *,
    now: datetime,
    max_skew_seconds: int,
) -> datetime | None:
    """Return the first timestamp outside ±max_skew_seconds, or None if all valid."""
    cutoff = timedelta(seconds=max_skew_seconds)
    utc_now = ensure_utc(now)
    for ts in timestamps:
        if abs(ensure_utc(ts) - utc_now) > cutoff:
            return ts
    return None
