"""Contract and security tests for Phase H1 hostagent ingest & inventory."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from containerguard.core.config import get_settings
from containerguard.core.db import Base, init_db
from containerguard.core.security import generate_host_token
from containerguard.inventory.service import effective_host_status, mark_stale_hosts_offline
from containerguard.models.evidence import Evidence
from containerguard.models.inventory import ContainerInstance, Host, Workload
from tests.fixtures.fake_hostagent import (
    make_container_payload,
    make_heartbeat_payload,
    make_snapshot_batch,
)


async def _create_host(
    db_session: AsyncSession, hostname: str = "vm-ubuntu-01"
) -> tuple[Host, str]:
    raw_token, prefix, token_hash = generate_host_token()
    host = Host(
        hostname=hostname,
        status="unknown",
        token_prefix=prefix,
        token_hash=token_hash,
    )
    db_session.add(host)
    await db_session.commit()
    return host, raw_token


@pytest.mark.asyncio
async def test_internal_auth_and_cookie_separation(
    app_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, raw_token = await _create_host(db_session)

    # Missing Bearer token -> 401 RFC 9457
    missing = await app_client.post(
        "/internal/v1/hostagent/heartbeat",
        json=make_heartbeat_payload(),
    )
    assert missing.status_code == 401
    assert missing.headers["content-type"].startswith("application/problem+json")

    # Cookie on internal route -> 401
    cookie_attempt = await app_client.post(
        "/internal/v1/hostagent/heartbeat",
        json=make_heartbeat_payload(),
        headers={
            "Authorization": f"Bearer {raw_token}",
            "Cookie": "cg_session=some-session",
        },
    )
    assert cookie_attempt.status_code == 401
    assert "Session cookies" in cookie_attempt.json()["detail"]

    # Wrong Bearer token -> 401
    bad_token = await app_client.post(
        "/internal/v1/hostagent/heartbeat",
        json=make_heartbeat_payload(),
        headers={"Authorization": "Bearer cgh_invalid.secret"},
    )
    assert bad_token.status_code == 401


@pytest.mark.asyncio
async def test_heartbeat_and_offline_after_three_missed_heartbeats(
    app_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host, raw_token = await _create_host(db_session)

    resp = await app_client.post(
        "/internal/v1/hostagent/heartbeat",
        json=make_heartbeat_payload(buffer_depth=3, overflow_count=1),
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["host_id"] == str(host.id)
    assert body["offline_threshold_seconds"] == 45

    await db_session.refresh(host)
    assert host.status == "online"
    assert host.buffer_overflow_count == 1
    assert host.last_heartbeat_at is not None

    # 30s later -> still online
    t_30s = host.last_heartbeat_at + timedelta(seconds=30)
    assert effective_host_status(host, now=t_30s, offline_after_seconds=45) == "online"

    # 46s later (> 3 missed 15s heartbeats) -> offline
    t_46s = host.last_heartbeat_at + timedelta(seconds=46)
    assert effective_host_status(host, now=t_46s, offline_after_seconds=45) == "offline"
    updated = await mark_stale_hosts_offline(db_session, now=t_46s, offline_after_seconds=45)
    assert updated == 1
    await db_session.refresh(host)
    assert host.status == "offline"


@pytest.mark.asyncio
async def test_snapshot_ingest_dedup_recreation_and_redaction(
    app_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host, raw_token = await _create_host(db_session)
    headers = {"Authorization": f"Bearer {raw_token}"}
    now = datetime.now(UTC)

    # First snapshot with raw env secrets & disposable label
    c1 = make_container_payload(
        docker_id="a" * 64,
        disposable=True,
        include_raw_env=True,
        labels={
            "com.docker.compose.project": "demo",
            "com.docker.compose.service": "api",
            "api_secret": "do-not-store",
        },
        now=now,
    )
    snap1 = make_snapshot_batch(snapshot_id="snap-1", containers=[c1], now=now)
    r1 = await app_client.post("/internal/v1/hostagent/snapshots", json=snap1, headers=headers)
    assert r1.status_code == 200
    assert r1.json() == {
        "snapshot_id": "snap-1",
        "containers_upserted": 1,
        "containers_removed": 0,
        "evidence_created": 1,
        "evidence_reused": 0,
    }

    # Verify secret env values were never persisted
    evd_rows = (await db_session.execute(select(Evidence))).scalars().all()
    assert len(evd_rows) == 1
    serialized_evd = json.dumps(evd_rows[0].payload)
    assert "super-secret-db-password-123" not in serialized_evd
    assert "ghp_1234567890" not in serialized_evd
    assert "do-not-store" not in serialized_evd
    assert "DATABASE_PASSWORD" not in evd_rows[0].payload["env_keys"]
    assert "APP_PORT" in evd_rows[0].payload["env_keys"]

    # Re-sending unchanged snapshot reuses evidence and bumps last_seen_at
    later = now + timedelta(seconds=10)
    snap2 = make_snapshot_batch(snapshot_id="snap-2", containers=[c1], now=later)
    r2 = await app_client.post("/internal/v1/hostagent/snapshots", json=snap2, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["evidence_created"] == 0
    assert r2.json()["evidence_reused"] == 1

    # Recreating container (new docker_id, same compose service) keeps workload & marks old removed
    c2 = make_container_payload(docker_id="b" * 64, now=later)
    snap3 = make_snapshot_batch(snapshot_id="snap-3", containers=[c2], complete=True, now=later)
    r3 = await app_client.post("/internal/v1/hostagent/snapshots", json=snap3, headers=headers)
    assert r3.status_code == 200
    assert r3.json()["containers_upserted"] == 1
    assert r3.json()["containers_removed"] == 1

    workloads = (await db_session.execute(select(Workload))).scalars().all()
    assert len(workloads) == 1
    instances = (
        (await db_session.execute(select(ContainerInstance).order_by(ContainerInstance.docker_id)))
        .scalars()
        .all()
    )
    assert len(instances) == 2
    assert instances[0].workload_id == instances[1].workload_id
    assert instances[0].removed_at is not None
    assert instances[0].is_disposable is True
    assert instances[1].removed_at is None


@pytest.mark.asyncio
async def test_events_ingest_idempotent_on_dedup_key(
    app_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, raw_token = await _create_host(db_session)
    headers = {"Authorization": f"Bearer {raw_token}"}
    now = datetime.now(UTC)

    c1 = make_container_payload(docker_id="c" * 64, now=now)
    batch = {
        "events": [
            {
                "dedup_key": "evt-" + ("1" * 32),
                "observed_at": now.isoformat(),
                "action": "start",
                "docker_id": "c" * 64,
                "snapshot": c1,
            },
            {
                "dedup_key": "evt-" + ("1" * 32),
                "observed_at": now.isoformat(),
                "action": "start",
                "docker_id": "c" * 64,
            },
        ]
    }
    r1 = await app_client.post("/internal/v1/hostagent/events", json=batch, headers=headers)
    assert r1.status_code == 200
    assert r1.json() == {"accepted": 1, "deduplicated": 1}

    # Re-posting the same dedup_key is ignored
    r2 = await app_client.post(
        "/internal/v1/hostagent/events",
        json={"events": [batch["events"][0]]},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json() == {"accepted": 0, "deduplicated": 1}

    # Destroy event marks instance removed
    r3 = await app_client.post(
        "/internal/v1/hostagent/events",
        json={
            "events": [
                {
                    "dedup_key": "evt-" + ("2" * 32),
                    "observed_at": (now + timedelta(seconds=5)).isoformat(),
                    "action": "destroy",
                    "docker_id": "c" * 64,
                }
            ]
        },
        headers=headers,
    )
    assert r3.status_code == 200
    assert r3.json() == {"accepted": 1, "deduplicated": 0}
    inst = (
        await db_session.execute(
            select(ContainerInstance).where(ContainerInstance.docker_id == "c" * 64)
        )
    ).scalar_one()
    assert inst.removed_at is not None


@pytest.mark.asyncio
async def test_ingest_limits_skew_payload_size_and_rate_limit(
    app_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, raw_token = await _create_host(db_session)
    headers = {"Authorization": f"Bearer {raw_token}"}

    # Skew > 5 min -> 422
    stale_ts = datetime.now(UTC) - timedelta(minutes=6)
    skew_resp = await app_client.post(
        "/internal/v1/hostagent/snapshots",
        json=make_snapshot_batch(now=stale_ts),
        headers=headers,
    )
    assert skew_resp.status_code == 422
    assert skew_resp.headers["content-type"].startswith("application/problem+json")

    # Body > 1 MiB -> 413
    oversized = b'{"snapshot_id":"x","pad":"' + (b"a" * 1_050_000) + b'"}'
    big_resp = await app_client.post(
        "/internal/v1/hostagent/snapshots",
        content=oversized,
        headers={**headers, "Content-Type": "application/json"},
    )
    assert big_resp.status_code == 413

    # Rate limit: unit check 50 req/s exact bound + endpoint 429 verification
    import containerguard.core.security as sec_mod
    from containerguard.core.config import Settings, get_settings
    from containerguard.core.security import HostRateLimiter
    from containerguard.main import create_app

    limiter = HostRateLimiter(max_per_second=50)
    host_row = (await db_session.execute(select(Host))).scalar_one()
    for _ in range(50):
        assert limiter.check_and_record(host_row.id, now=100.0) is None
    assert limiter.check_and_record(host_row.id, now=100.5) == 1
    assert limiter.check_and_record(host_row.id, now=101.1) is None

    sec_mod._host_rate_limiter = None
    tight_settings = Settings(
        env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        session_secret="test-only-session-secret-minimum-32-chars",
        ingest_rate_limit_per_sec=2,
    )
    tight_app = create_app(tight_settings)
    tight_app.dependency_overrides[get_settings] = lambda: tight_settings
    from httpx import ASGITransport

    async with AsyncClient(
        transport=ASGITransport(app=tight_app),
        base_url="http://testserver",
    ) as tight_client:
        r_ok1 = await tight_client.post(
            "/internal/v1/hostagent/heartbeat",
            json=make_heartbeat_payload(),
            headers=headers,
        )
        r_ok2 = await tight_client.post(
            "/internal/v1/hostagent/heartbeat",
            json=make_heartbeat_payload(),
            headers=headers,
        )
        r_429 = await tight_client.post(
            "/internal/v1/hostagent/heartbeat",
            json=make_heartbeat_payload(),
            headers=headers,
        )
        assert r_ok1.status_code == 200
        assert r_ok2.status_code == 200
        assert r_429.status_code == 429
        assert "Retry-After" in r_429.headers


@pytest.mark.asyncio
async def test_cli_register_host(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "host_cli.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    manager = init_db(db_url)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await manager.close()

    monkeypatch.setenv("CG_DATABASE_URL", db_url)
    get_settings.cache_clear()
    try:
        from containerguard.cli import register_host

        action1, tok1 = await register_host("ubuntu-demo")
        action2, tok2 = await register_host("ubuntu-demo")
        assert action1 == "created"
        assert action2 == "rotated"
        assert tok1.startswith("cgh_")
        assert tok1 != tok2
    finally:
        get_settings.cache_clear()
