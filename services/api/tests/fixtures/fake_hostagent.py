"""Fake host-agent telemetry fixtures for standalone H1 testing.

# STUB(akif-integration): Replaces live pushes from services/hostagent/cg_hostagent
until Akif integrates the real collector. Follows docs/06-api-spec.md §4 and
docs/02-requirements-srs.md FR-INV-05.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def make_container_payload(
    *,
    docker_id: str = "a" * 64,
    name: str = "/demo-api",
    image_ref: str = "nginx:1.25",
    image_digest: str = "sha256:" + ("1" * 64),
    state: str = "running",
    labels: dict[str, str] | None = None,
    privileged: bool = False,
    disposable: bool = False,
    include_raw_env: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a fake NormalizedContainer JSON payload matching docs/06 + FR-INV-05."""
    ts = (now or datetime.now(UTC)).isoformat()
    merged_labels = dict(
        labels
        or {
            "com.docker.compose.project": "demo",
            "com.docker.compose.service": "api",
        }
    )
    if disposable:
        merged_labels["containerguard.disposable"] = "true"

    payload: dict[str, Any] = {
        "docker_id": docker_id,
        "name": name,
        "image_ref": image_ref,
        "image_digest": image_digest,
        "state": state,
        "user": "1000:1000",
        "privileged": privileged,
        "cap_add": [],
        "cap_drop": ["ALL"],
        "pid_mode": "",
        "network_mode": "bridge",
        "ipc_mode": "",
        "uts_mode": "",
        "userns_mode": "",
        "mounts": [
            {
                "source": "/var/lib/demo",
                "destination": "/data",
                "mode": "ro",
                "rw": False,
                "type": "bind",
            }
        ],
        "ports": [
            {
                "container_port": 80,
                "protocol": "tcp",
                "host_ip": "127.0.0.1",
                "host_port": 8080,
            }
        ],
        "security_opt": ["no-new-privileges:true"],
        "readonly_rootfs": True,
        "memory_limit": 268435456,
        "nano_cpus": 500000000,
        "cpu_quota": 0,
        "pids_limit": 128,
        "labels": merged_labels,
        "env_keys": ["APP_ENV", "LOG_LEVEL"],
        "created_at": ts,
        "started_at": ts,
    }
    if include_raw_env:
        # Simulate untrusted input attempting to smuggle raw env secrets
        payload["env"] = {
            "APP_PORT": "8080",
            "DATABASE_PASSWORD": "super-secret-db-password-123",
            "GITHUB_TOKEN": "ghp_1234567890abcdefghijklmnop",
        }
    return payload


def make_snapshot_batch(
    *,
    snapshot_id: str = "snap-001",
    containers: list[dict[str, Any]] | None = None,
    images: list[dict[str, Any]] | None = None,
    complete: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a fake POST /internal/v1/hostagent/snapshots payload."""
    ts = (now or datetime.now(UTC)).isoformat()
    ctr_list = containers if containers is not None else [make_container_payload(now=now)]
    img_list = (
        images
        if images is not None
        else [
            {
                "digest": "sha256:" + ("1" * 64),
                "repo_tags": ["nginx:1.25"],
            }
        ]
    )
    return {
        "snapshot_id": snapshot_id,
        "observed_at": ts,
        "containers": ctr_list,
        "images": img_list,
        "complete": complete,
    }


def make_heartbeat_payload(*, buffer_depth: int = 0, overflow_count: int = 0) -> dict[str, Any]:
    """Build a fake POST /internal/v1/hostagent/heartbeat payload."""
    return {
        "agent_version": "0.1.0",
        "docker_version": "27.3.1",
        "kernel": "6.8.0-45-generic",
        "os_release": "Ubuntu 24.04.1 LTS",
        "buffer_depth": buffer_depth,
        "overflow_count": overflow_count,
    }
