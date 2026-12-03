"""Redaction filter applied before persistence and before any LLM-bound content.

This module handles untrusted container metadata (environment keys, labels,
image metadata, and event payloads) to ensure secrets are never persisted.
"""

from __future__ import annotations

import math
import re
from typing import Any

REDACTED = "[REDACTED]"

_SECRET_KEY_RE = re.compile(
    r"(secret|token|password|passwd|pwd|api[_-]?key|private[_-]?key|auth|credential|bearer|jwt|cookie|session)",
    re.IGNORECASE,
)

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"-----BEGIN [A-Z0-9 ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]+ PRIVATE KEY-----"
    ),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"://([^:/@\s]+):([^/@\s]+)@"),
)


def _shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def is_secret_key(key: str) -> bool:
    """Return True if a key name matches known secret/credential patterns."""
    return bool(_SECRET_KEY_RE.search(key))


def redact_string(value: str) -> str:
    """Redact known secret patterns and high-entropy credentials from text."""
    result = value
    for idx, pattern in enumerate(_SECRET_VALUE_PATTERNS):
        if idx == len(_SECRET_VALUE_PATTERNS) - 1:
            result = pattern.sub(r"://\1:[REDACTED]@", result)
        else:
            result = pattern.sub(REDACTED, result)

    # Flag standalone high-entropy token-like strings (no spaces, >= 28 chars)
    if (
        len(result) >= 28
        and " " not in result
        and "/" not in result
        and ":" not in result
        and _shannon_entropy(result) >= 4.2
    ):
        return REDACTED
    return result


def extract_safe_env_keys(raw_env: Any) -> list[str]:
    """Extract only non-secret environment variable key names; drop all values."""
    keys: list[str] = []
    if isinstance(raw_env, dict):
        candidates = [str(k) for k in raw_env]
    elif isinstance(raw_env, list):
        candidates = []
        for item in raw_env:
            if isinstance(item, str):
                key = item.split("=", 1)[0].strip()
                if key:
                    candidates.append(key)
    else:
        return []

    seen: set[str] = set()
    for key in candidates:
        if not key or is_secret_key(key):
            continue
        if key not in seen:
            seen.add(key)
            keys.append(key)
    return sorted(keys)


def redact_labels(labels: dict[str, str]) -> dict[str, str]:
    """Redact secret-like label values while preserving safe metadata labels."""
    clean: dict[str, str] = {}
    for k, v in labels.items():
        if is_secret_key(k):
            clean[k] = REDACTED
        else:
            clean[k] = redact_string(v)
    return clean


def redact_payload(obj: Any) -> Any:
    """Recursively redact an untrusted JSON-compatible payload before storage."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for key, val in obj.items():
            key_str = str(key)
            if key_str in {"env", "Env", "env_vars", "environment"}:
                out["env_keys"] = extract_safe_env_keys(val)
                continue
            if is_secret_key(key_str) and key_str not in {"env_keys", "dedup_key", "identity_key"}:
                out[key_str] = REDACTED
                continue
            if key_str == "labels" and isinstance(val, dict):
                out[key_str] = redact_labels({str(lk): str(lv) for lk, lv in val.items()})
                continue
            out[key_str] = redact_payload(val)
        return out
    if isinstance(obj, list):
        return [redact_payload(item) for item in obj]
    if isinstance(obj, str):
        return redact_string(obj)
    return obj
