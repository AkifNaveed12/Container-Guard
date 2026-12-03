"""Inventory ORM models: hosts, workloads, images, container_instances."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from containerguard.core.db import Base, uuid7

StringListType = JSON().with_variant(postgresql.ARRAY(Text), "postgresql")


class Host(Base):
    """Monitored Docker host running cg-hostagent."""

    __tablename__ = "hosts"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    hostname: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    os_release: Mapped[str | None] = mapped_column(String(255), nullable=True)
    kernel: Mapped[str | None] = mapped_column(String(255), nullable=True)
    docker_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    buffer_overflow_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_prefix: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )


class Workload(Base):
    """Stable logical workload identity surviving container recreation."""

    __tablename__ = "workloads"
    __table_args__ = (UniqueConstraint("host_id", "identity_key", name="uq_workloads_host_key"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    host_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    identity_key: Mapped[str] = mapped_column(String(512), nullable=False)
    identity_confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="high")
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    compose_project: Mapped[str | None] = mapped_column(String(255), nullable=True)
    compose_service: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )


class Image(Base):
    """Container image keyed by host and digest."""

    __tablename__ = "images"
    __table_args__ = (UniqueConstraint("host_id", "digest", name="uq_images_host_digest"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    host_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    digest: Mapped[str] = mapped_column(String(255), nullable=False)
    repo_tags: Mapped[list[str]] = mapped_column(StringListType, nullable=False, default=list)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )


class ContainerInstance(Base):
    """Specific Docker container instance identified by (host_id, docker_id)."""

    __tablename__ = "container_instances"
    __table_args__ = (
        UniqueConstraint("host_id", "docker_id", name="uq_container_instances_host_docker"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    host_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workload_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workloads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    docker_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    image_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("images.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at_docker: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_snapshot_evidence_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "evidence.id",
            name="fk_container_instances_current_snapshot_evidence",
            ondelete="SET NULL",
            use_alter=True,
        ),
        nullable=True,
    )
    is_disposable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
