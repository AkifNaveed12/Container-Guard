"""Unit tests for secret redaction and workload identity resolution."""

from __future__ import annotations

from containerguard.core.redaction import (
    REDACTED,
    extract_safe_env_keys,
    redact_labels,
    redact_payload,
)
from containerguard.inventory.identity import image_repo_from_ref, resolve_workload_identity


def test_extract_safe_env_keys_drops_values_and_secret_names() -> None:
    keys = extract_safe_env_keys(
        {
            "APP_ENV": "production",
            "DB_PASSWORD": "leaked-password",
            "API_TOKEN": "leaked-token",
            "PORT": "8000",
        }
    )
    assert keys == ["APP_ENV", "PORT"]

    list_keys = extract_safe_env_keys(["FOO=bar", "AWS_SECRET_ACCESS_KEY=xyz", "LOG_LEVEL=info"])
    assert list_keys == ["FOO", "LOG_LEVEL"]


def test_redact_labels_and_payload_strips_secrets() -> None:
    labels = redact_labels(
        {
            "com.docker.compose.project": "demo",
            "api_token": "secret123",
            "note": "Authorization: Bearer abcdef1234567890",
            "gh": "ghp_1234567890abcdefghijklmnop",
            "dsn": "postgres://user:secretpass@db:5432/app",
        }
    )
    assert labels["com.docker.compose.project"] == "demo"
    assert labels["api_token"] == REDACTED
    assert "abcdef1234567890" not in labels["note"]
    assert labels["gh"] == REDACTED
    assert "secretpass" not in labels["dsn"]

    cleaned = redact_payload(
        {
            "env": {"APP_MODE": "dev", "JWT_SECRET": "topsecret"},
            "nested": {"aws": "AKIAIOSFODNN7EXAMPLE"},
        }
    )
    assert "env" not in cleaned
    assert cleaned["env_keys"] == ["APP_MODE"]
    assert cleaned["nested"]["aws"] == REDACTED


def test_workload_identity_resolution_rules() -> None:
    compose_id = resolve_workload_identity(
        container_name="/demo-api-1",
        image_ref="ghcr.io/org/api:1.0",
        labels={
            "com.docker.compose.project": "demo",
            "com.docker.compose.service": "api",
            "containerguard.workload": "ignored-when-compose",
        },
    )
    assert compose_id.identity_key == "compose:demo/api"
    assert compose_id.identity_confidence == "high"

    explicit_id = resolve_workload_identity(
        container_name="/worker-1",
        image_ref="redis:7",
        labels={"containerguard.workload": "cache-primary"},
    )
    assert explicit_id.identity_key == "label:cache-primary"
    assert explicit_id.identity_confidence == "high"

    weak_id = resolve_workload_identity(
        container_name="/standalone-app",
        image_ref="localhost:5000/team/app:v2@sha256:abc",
        labels={},
    )
    assert weak_id.identity_key == "name:standalone-app|repo:localhost:5000/team/app"
    assert weak_id.identity_confidence == "low"
    assert image_repo_from_ref("nginx:1.25") == "nginx"
