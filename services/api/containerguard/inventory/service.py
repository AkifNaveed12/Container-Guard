"""Inventory queries and host liveness reconciliation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.models.inventory import Host


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def effective_host_status(
    host: Host,
    *,
    now: datetime | None = None,
    offline_after_seconds: int = 45,
) -> str:
    """Compute host status taking 3 missed heartbeats (45s) into account."""
    if host.last_heartbeat_at is None:
        return host.status
    current = datetime.now(UTC) if now is None else _ensure_utc(now)
    last_hb = _ensure_utc(host.last_heartbeat_at)
    if current - last_hb > timedelta(seconds=offline_after_seconds):
        return "offline"
    return host.status


async def mark_stale_hosts_offline(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    offline_after_seconds: int = 45,
) -> int:
    """Mark online hosts as offline after 3 missed heartbeats (default 45s)."""
    current = datetime.now(UTC) if now is None else _ensure_utc(now)
    cutoff = current - timedelta(seconds=offline_after_seconds)
    stmt = (
        update(Host)
        .where(
            Host.status == "online",
            Host.last_heartbeat_at.is_not(None),
            Host.last_heartbeat_at < cutoff,
        )
        .values(status="offline")
        .execution_options(synchronize_session=False)
    )
    result = cast(CursorResult[Any], await db.execute(stmt))
    await db.commit()
    db.expire_all()
    return int(result.rowcount or 0)
