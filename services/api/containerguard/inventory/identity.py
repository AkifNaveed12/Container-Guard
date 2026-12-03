"""Workload identity resolution per docs/05-data-model.md §3.

This module processes untrusted container names, image references, and labels
to derive deterministic logical workload keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class WorkloadIdentity:
    """Resolved logical workload identity."""

    identity_key: str
    identity_confidence: Literal["high", "low"]
    display_name: str
    compose_project: str | None
    compose_service: str | None


def image_repo_from_ref(image_ref: str) -> str:
    """Extract repository portion without tag or digest from an image reference."""
    ref = image_ref.strip()
    if "@" in ref:
        ref = ref.split("@", 1)[0]
    last_slash = ref.rfind("/")
    last_colon = ref.rfind(":")
    if last_colon > last_slash:
        ref = ref[:last_colon]
    return ref or "unknown"


def resolve_workload_identity(
    *,
    container_name: str,
    image_ref: str,
    labels: dict[str, str],
) -> WorkloadIdentity:
    """Resolve stable workload identity from compose labels, explicit label, or fallback."""
    clean_name = container_name.lstrip("/").strip() or "unnamed"
    compose_project = labels.get("com.docker.compose.project", "").strip()
    compose_service = labels.get("com.docker.compose.service", "").strip()

    if compose_project and compose_service:
        return WorkloadIdentity(
            identity_key=f"compose:{compose_project}/{compose_service}",
            identity_confidence="high",
            display_name=f"{compose_project}/{compose_service}",
            compose_project=compose_project,
            compose_service=compose_service,
        )

    explicit_workload = labels.get("containerguard.workload", "").strip()
    if explicit_workload:
        return WorkloadIdentity(
            identity_key=f"label:{explicit_workload}",
            identity_confidence="high",
            display_name=explicit_workload,
            compose_project=None,
            compose_service=None,
        )

    repo = image_repo_from_ref(image_ref)
    return WorkloadIdentity(
        identity_key=f"name:{clean_name}|repo:{repo}",
        identity_confidence="low",
        display_name=clean_name,
        compose_project=None,
        compose_service=None,
    )
