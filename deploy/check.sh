#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="${1:-deploy/compose.yaml}"

echo "[check] Verifying $COMPOSE_FILE security posture..."

# 1. NFR-04 / Rule 1: No Compose service ever mounts docker.sock
if grep -E "docker\.sock" "$COMPOSE_FILE" >/dev/null 2>&1; then
  echo "FAIL: docker.sock reference found in $COMPOSE_FILE" >&2
  exit 1
fi
echo "PASS: No docker.sock mount in $COMPOSE_FILE"

# 2. Rule 2: API and web bound strictly to 127.0.0.1
if ! grep -E '"127\.0\.0\.1:8000:8000"' "$COMPOSE_FILE" >/dev/null 2>&1; then
  echo "FAIL: api must bind strictly to 127.0.0.1:8000" >&2
  exit 1
fi
if ! grep -E '"127\.0\.0\.1:3000:3000"' "$COMPOSE_FILE" >/dev/null 2>&1; then
  echo "FAIL: web must bind strictly to 127.0.0.1:3000" >&2
  exit 1
fi
echo "PASS: api (127.0.0.1:8000) and web (127.0.0.1:3000) loopback bindings verified"

# 3. Rule 2: db service must not expose host ports
if awk '/^  db:/{flag=1;next}/^  [a-zA-Z0-9_-]+:/{flag=0}flag' "$COMPOSE_FILE" | grep -E '^\s+ports:' >/dev/null 2>&1; then
  echo "FAIL: db service exposes ports outside the Compose network" >&2
  exit 1
fi
echo "PASS: db is internal-only"

# 4. Rule 6: APPROVAL_KEY must never appear in worker or web
for svc in worker web; do
  if awk -v s="  $svc:" '$0 ~ "^" s {flag=1;next}/^  [a-zA-Z0-9_-]+:/{flag=0}flag' "$COMPOSE_FILE" | grep -E 'APPROVAL_KEY' >/dev/null 2>&1; then
    echo "FAIL: APPROVAL_KEY must never be passed to $svc" >&2
    exit 1
  fi
done
echo "PASS: APPROVAL_KEY absent from worker/web"

# 5. Rule 12: Ensure no .env or private keys are tracked in git
if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  tracked_secrets=$(git ls-files | grep -E '(^|/)\.env$|\.pem$|\.key$' || true)
  if [ -n "$tracked_secrets" ]; then
    echo "FAIL: Tracked secret files detected:" >&2
    echo "$tracked_secrets" >&2
    exit 1
  fi
  echo "PASS: No .env or key files tracked in git"
fi

echo "[check] All deployment security checks passed."
