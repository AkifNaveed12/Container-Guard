# so-far-work.md — Hamza

## Current status
Phase H0 (Foundations) implemented on branch `feat/h0-foundations` as of 2026-12-03; static checks, unit/API security tests, Next.js build, and `deploy/check.sh` passed, while live Docker Compose (`db`/`api`/`web`) and PostgreSQL 16 migration verification remain pending until Docker/Ubuntu VM is running.

## Completed phases
| Phase | Date | Branch | Requirement IDs | Tests run / result |
|---|---|---|---|---|
| H0 Foundations (code & unit/build gates) | 2026-12-03 | `feat/h0-foundations` | FR-AUTH-01, FR-AUTH-02, FR-AUTH-03 (boundary guard), NFR-04, NFR-10, NFR-11, NFR-12 | `ruff check` + `ruff format --check` pass; `mypy containerguard` pass; `pytest` 12/12 passed (84% cov, in-memory SQLite); `next lint`, `tsc --noEmit`, `prettier --check`, `next build` pass; `deploy/check.sh` pass |

## What was built
- **Repo & CI**: `.gitignore`, `.pre-commit-config.yaml`, `.secrets.baseline`, `Makefile`, `pnpm-workspace.yaml`, `package.json`, `.prettierrc.json`, `.github/workflows/ci.yml`, `policies/.gitkeep`, `scripts/.gitkeep`, `tests/fixtures/.gitkeep`, `eval/.gitkeep`.
- **Backend (`services/api/`)**:
  - `pyproject.toml`, `uv.lock`, `Dockerfile`, `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_baseline_users.py` (`users` table).
  - `containerguard/core/`: `config.py` (`pydantic-settings`), `logging.py` (`structlog` JSON + `request_id`), `db.py` (async SQLAlchemy + RFC 9562 `uuid7`), `errors.py` (RFC 9457 `application/problem+json`), `security.py` (`argon2-cffi` argon2id, HMAC-SHA256 `httpOnly` `SameSite=Strict` `cg_session` cookie, session-bound `csrf_token` + `X-CSRF-Token`, `LoginRateLimiter`, public/internal token vs cookie separation).
  - `containerguard/models/user.py`, `containerguard/api/v1/auth.py` (`POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`), `containerguard/main.py` (`GET /healthz`, `GET /api/openapi.json`), `containerguard/cli.py` (`cg-api bootstrap-admin`), `containerguard/export_openapi.py`.
  - Tests: `services/api/tests/conftest.py`, `test_healthz_and_errors.py`, `test_auth_and_security.py`.
- **Contracts (`packages/contracts/`)**:
  - `package.json`, `openapi.json`, `src/schema.d.ts` (generated via `openapi-typescript`), `src/index.ts`.
- **Web (`apps/web/`)**:
  - `package.json`, `pnpm-lock.yaml`, `tsconfig.json` (strict), `next.config.ts` (strict CSP/security headers + `/api/*` rewrite), `tailwind.config.ts`, `.eslintrc.json`, `Dockerfile`, `DESIGN_SYSTEM.md`.
  - `src/app/globals.css` (dark-mode first + light mode CSS tokens), `src/app/layout.tsx`, `src/app/healthz/route.ts`, `src/app/login/page.tsx`, `src/app/page.tsx` (H0 overview shell with loading/error/theme/logout states), `src/components/providers.tsx`, `src/components/severity-badge.tsx`, `src/lib/api.ts`, `src/lib/utils.ts`.
- **Deploy (`deploy/`)**:
  - `deploy/compose.yaml` (`db`, `api`, `web` — no `docker.sock`, loopback bindings, internal `db`), `deploy/.env.example`, `deploy/check.sh`.

## Decisions & deviations from docs
- **CSRF cookie name**: Named `csrf_token` to match `docs/06-api-spec.md` §2, HMAC-bound to the session ID (`sid`) alongside `cg_session` (`httpOnly`, `SameSite=Strict`).
- **Offline font stack**: Used system UI and monospace stacks in `apps/web/tailwind.config.ts` / `globals.css` instead of `next/font/google` so `next build` succeeds without internet access in CI/offline VM demos.
- **SQLite unit tests**: Used `aiosqlite` in H0 unit tests because Docker Desktop is not running on the current Windows host; PostgreSQL 16 live migration and `testcontainers` verification remain to be run with Docker active.
- **Design system without `ui-ux-pro-max`**: The `ui-ux-pro-max` skill was not installed in the environment; created `apps/web/DESIGN_SYSTEM.md` using dark-mode-first security dashboard tokens and WCAG AA contrast rules.

## Stubs awaiting Akif integration
None yet in H0 (`rules.evaluate`, hostagent push payloads, and LangGraph replay stubs begin in H1/H2/H6).

## Akif updates received and applied
None yet.

## Security checks done
- **Rule 1 (No `docker.sock` in Compose)**: Verified via `deploy/check.sh` on `deploy/compose.yaml`.
- **Rule 2 (`127.0.0.1:8000` / `127.0.0.1:3000`, `db` internal-only)**: Verified via `deploy/check.sh`.
- **Rule 3 (Public vs Internal auth separation)**: Unit-tested in `test_public_route_rejects_bearer_service_token` and `test_internal_route_rejects_session_cookie`.
- **Rule 5 (CSRF, rate limit, argon2id)**: Unit-tested in `test_argon2id_hash_and_verify`, `test_login_me_csrf_logout_flow`, and `test_login_rate_limit`.
- **Rule 6 (`APPROVAL_KEY` never in `web`/`worker`)**: Verified via `deploy/check.sh`.
- **Rule 10 (RFC 9457 with `request_id`, no stack traces, no `shell=True`)**: Verified in `test_healthz_unavailable_returns_rfc9457` and `test_validation_error_returns_rfc9457`.
- **Rule 11 (No `dangerouslySetInnerHTML`, strict CSP/headers)**: Configured in `apps/web/next.config.ts` and JSX rendering.
- **Rule 12 (No committed `.env` or keys, `.env.example` documented)**: Verified via `deploy/check.sh` and `.gitignore`.

## Open questions / blockers
1. **Docker Desktop / Ubuntu VM**: Docker daemon is not running on this Windows host, so `docker compose up`, live Postgres 16 `alembic upgrade head`, live `cg-api bootstrap-admin`, and live Compose `/healthz` checks have not been executed yet.
2. **Doc clarification (`03-architecture.md` vs `06-api-spec.md`)**: `03-architecture.md` §4.1 references `/internal/v1/collector/events`, whereas `06-api-spec.md` §4 specifies `/internal/v1/hostagent/*` (proceeding with `06-api-spec.md` for H1 unless told otherwise).
3. **Doc clarification for future H8 (`05-data-model.md` vs `06-api-spec.md`)**: Whether `GET /approvals?status=pending` keys by `proposal_id` before an `approvals` row is created on decision, or pre-creates a `pending` `approvals` row.

## Next phase
Phase H1 (`start H1`) — Ingest & Inventory (`hosts`, `workloads`, `images`, `container_instances`, `evidence`, `/internal/v1/hostagent/{heartbeat,snapshots,events}`).
