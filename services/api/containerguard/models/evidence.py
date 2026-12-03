"""Evidence ORM model matching docs/05-data-model.md."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Sequence,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from containerguard.core.db import Base, uuid7

JsonPayloadType = JSON().with_variant(postgresql.JSONB(), "postgresql")

evidence_display_seq = Sequence("evidence_display_seq", start=1, increment=1)


class Evidence(Base):
    """Immutable, ID-tagged observed fact (INSERT-only for cg_app)."""

    __tablename__ = "evidence"
    __table_args__ = (
        UniqueConstraint(
            "source", "payload_sha256", "host_id", name="uq_evidence_source_hash_host"
        ),
        Index(
            "uq_evidence_host_kind_dedup",
            "host_id",
            "kind",
            "dedup_key",
            unique=True,
            postgresql_where=text("dedup_key IS NOT NULL"),
            sqlite_where=text("dedup_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    display_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    host_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    container_instance_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("container_instances.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    dedup_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonPayloadType, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
