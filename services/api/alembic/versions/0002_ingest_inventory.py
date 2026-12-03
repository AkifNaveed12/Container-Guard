"""Ingest and inventory schema: hosts, workloads, images, container_instances, evidence.

Revision ID: 0002_ingest_inventory
Revises: 0001_baseline_users
Create Date: 2026-12-03 15:10:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_ingest_inventory"
down_revision: str | Sequence[str] | None = "0001_baseline_users"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS evidence_display_seq START 1 INCREMENT 1"))

    op.create_table(
        "hosts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("hostname", sa.String(length=255), nullable=False),
        sa.Column("os_release", sa.String(length=255), nullable=True),
        sa.Column("kernel", sa.String(length=255), nullable=True),
        sa.Column("docker_version", sa.String(length=64), nullable=True),
        sa.Column("agent_version", sa.String(length=64), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="unknown"),
        sa.Column("buffer_overflow_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("token_prefix", sa.String(length=32), nullable=True),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("hostname"),
    )
    op.create_index("ix_hosts_token_prefix", "hosts", ["token_prefix"], unique=False)

    op.create_table(
        "workloads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("identity_key", sa.String(length=512), nullable=False),
        sa.Column(
            "identity_confidence",
            sa.String(length=16),
            nullable=False,
            server_default="high",
        ),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("compose_project", sa.String(length=255), nullable=True),
        sa.Column("compose_service", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["host_id"], ["hosts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("host_id", "identity_key", name="uq_workloads_host_key"),
    )
    op.create_index("ix_workloads_host_id", "workloads", ["host_id"], unique=False)

    op.create_table(
        "images",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("digest", sa.String(length=255), nullable=False),
        sa.Column(
            "repo_tags",
            sa.JSON().with_variant(postgresql.ARRAY(sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["host_id"], ["hosts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("host_id", "digest", name="uq_images_host_digest"),
    )
    op.create_index("ix_images_host_id", "images", ["host_id"], unique=False)

    op.create_table(
        "container_instances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("workload_id", sa.Uuid(), nullable=False),
        sa.Column("docker_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("image_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("created_at_docker", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_snapshot_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("is_disposable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(["host_id"], ["hosts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["image_id"], ["images.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workload_id"], ["workloads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("host_id", "docker_id", name="uq_container_instances_host_docker"),
    )
    op.create_index(
        "ix_container_instances_host_id", "container_instances", ["host_id"], unique=False
    )
    op.create_index(
        "ix_container_instances_image_id", "container_instances", ["image_id"], unique=False
    )
    op.create_index(
        "ix_container_instances_workload_id",
        "container_instances",
        ["workload_id"],
        unique=False,
    )

    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("display_id", sa.String(length=32), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("container_instance_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("dedup_key", sa.String(length=128), nullable=True),
        sa.Column(
            "payload",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["container_instance_id"],
            ["container_instances.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["host_id"], ["hosts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("display_id"),
        sa.UniqueConstraint(
            "source", "payload_sha256", "host_id", name="uq_evidence_source_hash_host"
        ),
    )
    op.create_index("ix_evidence_host_id", "evidence", ["host_id"], unique=False)
    op.create_index(
        "ix_evidence_container_instance_id",
        "evidence",
        ["container_instance_id"],
        unique=False,
    )
    op.create_index("ix_evidence_kind", "evidence", ["kind"], unique=False)
    op.create_index(
        "uq_evidence_host_kind_dedup",
        "evidence",
        ["host_id", "kind", "dedup_key"],
        unique=True,
        postgresql_where=sa.text("dedup_key IS NOT NULL"),
    )

    op.create_foreign_key(
        "fk_container_instances_current_snapshot_evidence",
        "container_instances",
        "evidence",
        ["current_snapshot_evidence_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_container_instances_current_snapshot_evidence",
        "container_instances",
        type_="foreignkey",
    )
    op.drop_index("uq_evidence_host_kind_dedup", table_name="evidence")
    op.drop_index("ix_evidence_kind", table_name="evidence")
    op.drop_index("ix_evidence_container_instance_id", table_name="evidence")
    op.drop_index("ix_evidence_host_id", table_name="evidence")
    op.drop_table("evidence")
    op.drop_index("ix_container_instances_workload_id", table_name="container_instances")
    op.drop_index("ix_container_instances_image_id", table_name="container_instances")
    op.drop_index("ix_container_instances_host_id", table_name="container_instances")
    op.drop_table("container_instances")
    op.drop_index("ix_images_host_id", table_name="images")
    op.drop_table("images")
    op.drop_index("ix_workloads_host_id", table_name="workloads")
    op.drop_table("workloads")
    op.drop_index("ix_hosts_token_prefix", table_name="hosts")
    op.drop_table("hosts")
    op.execute(sa.text("DROP SEQUENCE IF EXISTS evidence_display_seq"))
