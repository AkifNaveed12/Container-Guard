# so-far-work.md — Hamza

## Current status
Phase H1 (Ingest + inventory) implemented on branch `feat/h1-ingest-inventory` as of 2026-12-03; all backend checks (`ruff`, `mypy`, `pytest` 21/21 passed, 90% total / 90–96% `ingest/` coverage), OpenAPI/TS contract generation, frontend checks, and `deploy/check.sh` passed. Live Docker Compose / PostgreSQL 16 migration execution remains pending until Docker daemon / Ubuntu VM is active.

## Completed phases
| Phase | Date | Branch | Requirement IDs | Tests run / result |
|---|---|---|---|---|
| H0 Foundations (code & unit/build gates) | 2026-12-03 | `feat/h0-foundations` | FR-AUTH-01, FR-AUTH-02, FR-AUTH-03 (boundary guard), NFR-04, NFR-10, NFR-11, NFR-12 | `ruff`, `mypy`, `pytest` 12/12 passed (84% cov, SQLite); `next lint`, `tsc --noEmit`, `prettier --check`, `next build` pass; `deploy/check.sh` pass |
| H1 Ingest + inventory (code & unit/contract gates) | 2026-12-03 | `feat/h1-ingest-inventory` | FR-INV-01..08, FR-AUTH-03, NFR-05, NFR-10 | `ruff`, `mypy` (strict on `ingest.*`, `inventory.*`, `core.redaction`, `core.security`) pass; `pytest` 21/21 passed (90% total cov; `ingest/schemas.py` 96%, `ingest/service.py` 90%, `inventory/` 93–100%, SQLite); `deploy/check.sh` pass |

## What was built
### Phase H0
- **Repo & CI**: `.gitignore`, `.pre-commit-config.yaml`, `.secrets.baseline`, `Makefile`, `pnpm-workspace.yaml`, `package.json`, `.prettierrc.json`, `.github/workflows/ci.yml`, `policies/.gitkeep`, `scripts/.gitkeep`, `tests/fixtures/.gitkeep`, `eval/.gitkeep`.
- **Backend (`services/api/`)**: `core/config.py`, `core/logging.py`, `core/db.py` (UUIDv7), `core/errors.py` (RFC 9457), `core/security.py` (argon2id, HMAC session/CSRF, login rate limit), `models/user.py`, `api/v1/auth.py` (`/login`, `/logout`, `/me`), `main.py` (`/healthz`, `/api/openapi.json`), `cli.py` (`cg-api bootstrap-admin`), `alembic/versions/0001_baseline_users.py`.
- **Contracts & Web (`packages/contracts/`, `apps/web/`)**: OpenAPI TS schema, dark-mode-first security design system (`DESIGN_SYSTEM.md`), `/healthz`, `/login`, `/` H0 overview shell, CSP/security headers, `/api/*` rewrite.
- **Deploy (`deploy/`)**: `compose.yaml` (`db`, `api`, `web`), `.env.example`, `check.sh`.

### Phase H1
- **Schema & Migrations**: `models/inventory.py` (`Host`, `Workload`, `Image`, `ContainerInstance`), `models/evidence.py` (`Evidence`), `alembic/versions/0002_ingest_inventory.py` (`hosts`, `workloads`, `images`, `container_instances`, `evidence`, `evidence_display_seq` sequence).
- **Redaction & Internal Security**: `core/redaction.py` (drops raw env values, preserves safe `env_keys`, redacts secret keys/tokens/URLs/high-entropy strings), `core/security.py` (`generate_host_token`, `HostRateLimiter` 50 req/s, `enforce_ingest_body_limit` 1 MiB / 413, `require_host_agent` Bearer token bound to `host_id`), `cli.py` (`cg-api register-host`).
- **Inventory & Ingest**:
  - `inventory/identity.py` (`resolve_workload_identity`: compose labels -> `containerguard.workload` -> `name|repo` low-confidence fallback).
  - `inventory/service.py` (`effective_host_status`, `mark_stale_hosts_offline` after 3 missed 15s heartbeats = 45s).
  - `ingest/schemas.py` (`NormalizedContainer`, `NormalizedImage`, `HeartbeatRequest`, `SnapshotBatchRequest`, `EventsBatchRequest`, ±5 min clock skew validation).
  - `ingest/service.py` (`record_heartbeat`, `ingest_snapshot`, `ingest_events` with SHA-256 snapshot reuse, removal reconciliation on `complete=True`, and `dedup_key` idempotency).
  - `api/internal/hostagent.py` & `api/internal/router.py` (`POST /internal/v1/hostagent/heartbeat`, `/snapshots`, `/events`).
- **Fixtures & Tests**: `tests/fixtures/fake_hostagent.py`, `tests/test_redaction_and_identity.py`, `tests/test_ingest_hostagent.py`.

## Decisions & deviations from docs
- **CSRF cookie name (H0)**: Named `csrf_token` to match `docs/06-api-spec.md` §2, HMAC-bound to the session ID (`sid`) alongside `cg_session`.
- **Offline font stack (H0)**: System sans/mono stacks used so `next build` succeeds offline.
- **Host token prefix lookup (H1)**: Structured host tokens as `cgh_<12-hex>.<secret>` with indexed `hosts.token_prefix` + argon2id `hosts.token_hash` so `Authorization: Bearer <token>` maps to `host_id` in O(1) lookup without needing an extra header.
- **SQLite unit tests + greenlet coverage (H0/H1)**: Used `aiosqlite` for unit/contract tests while Docker Desktop is offline; enabled `concurrency = ["greenlet", "thread"]` in `pyproject.toml` for accurate async SQLAlchemy coverage. PostgreSQL 16 migration & `testcontainers` runs remain pending Docker.
- **Design system without `ui-ux-pro-max` (H0)**: Created `apps/web/DESIGN_SYSTEM.md` using dark-mode-first security dashboard tokens and WCAG AA contrast rules.

## Stubs awaiting Akif integration
| Stub | Location | Contract Followed | Status |
|---|---|---|---|
| Fake host-agent telemetry fixtures | `services/api/tests/fixtures/fake_hostagent.py` (`# STUB(akif-integration)`) | `docs/06-api-spec.md` §4 (`/heartbeat`, `/snapshots`, `/events`) and `docs/02` `FR-INV-05` | Active for standalone API tests until `cg-hostagent` collector is integrated |
| Snapshot rule evaluation hook | `services/api/containerguard/ingest/service.py` (`# STUB(akif-integration)`) | `docs/07-policy-rules.md` (`Rule = Callable[[NormalizedContainer, PolicyContext], RuleResult]`) | Placeholder comment at snapshot persistence; wired to stub `rules.evaluate` in Phase H2 |

## Akif updates received and applied
None yet.

## Security checks done
- **Rule 1 (`docker.sock` absent in Compose)**: Verified via `deploy/check.sh`.
- **Rule 2 (`127.0.0.1:8000` / `3000`, `db` internal-only)**: Verified via `deploy/check.sh`.
- **Rule 3 (Public vs Internal auth separation, host token argon2id + `host_id` binding)**: Verified in `test_public_route_rejects_bearer_service_token`, `test_internal_route_rejects_session_cookie`, and `test_internal_auth_and_cookie_separation`.
- **Rule 4 (Ingest ≤ 1 MiB -> 413, 50 req/s -> 429, ±5 min skew -> 422, `dedup_key` idempotency)**: Verified in `test_ingest_limits_skew_payload_size_and_rate_limit` and `test_events_ingest_idempotent_on_dedup_key`.
- **Rule 5 (CSRF, login rate limit, argon2id)**: Verified in `test_auth_and_security.py`.
- **Rule 6 (`APPROVAL_KEY` absent from `web`/`worker`)**: Verified via `deploy/check.sh`.
- **Rule 9 (No raw env values or secrets persisted)**: Verified in `test_redaction_and_identity.py` and `test_snapshot_ingest_dedup_recreation_and_redaction`.
- **Rule 10 (RFC 9457 with `request_id`, no stack traces, no `shell=True`)**: Verified in `test_healthz_and_errors.py` and `test_ingest_hostagent.py`.
- **Rule 11 (No `dangerouslySetInnerHTML`, strict CSP/headers)**: Configured in `apps/web/next.config.ts`.
- **Rule 12 (No committed `.env` or keys, `.env.example` documented)**: Verified via `deploy/check.sh`.

## Open questions / blockers
1. **Docker Desktop / Ubuntu VM**: Docker daemon is offline on Windows; live `docker compose up`, PostgreSQL 16 `alembic upgrade head` (`0001` & `0002`), live `cg-api` CLI against Postgres, and `testcontainers` remain to be run when Docker is active.
2. **Doc clarification (`03-architecture.md` vs `06-api-spec.md`)**: Used `/internal/v1/hostagent/*` per `06-api-spec.md` §4 rather than `/internal/v1/collector/events` in `03-architecture.md` §4.1.
3. **Doc clarification for future H8 (`05-data-model.md` vs `06-api-spec.md`)**: Confirm before H8 whether `GET /approvals?status=pending` keys by `proposal_id` before decision or pre-creates a `pending` `approvals` row.

## Next phase
Phase H2 (`start H2`) — Findings + SSE (`findings` table with partial UNIQUE, hook to `rules.evaluate` STUB, auto-resolve, incident open at ≥ high, LISTEN/NOTIFY → SSE with `Last-Event-ID`, `GET /containers`, `/containers/{id}`, `/findings`, `/stats/overview`).
