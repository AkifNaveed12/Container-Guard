# 12 — Development Environment & Conventions

## 1. Reference environment
| Item | Version / spec |
|---|---|
| Host for dev & demo | **Ubuntu 24.04 LTS VM** (VirtualBox / VMware / Hyper-V), 4 vCPU, 8 GB RAM (12 GB preferred), 60 GB disk |
| Kernel | Stock 6.8+ (needed for Falco modern eBPF; see ADR-007) |
| Docker Engine | ≥ 27 from the official Docker apt repo (not snap) |
| Python | 3.12 managed with `uv` |
| Node.js | 22 LTS with `pnpm` |
| PostgreSQL | 16 (container) |
| Trivy | pinned version, installed to `/usr/local/bin` |
| Falco | pinned version, `modern_ebpf` driver (Phase 3) |
| Editor | VS Code on Windows → **Remote-SSH** into the VM. All commands run in the VM. |

### VM setup checklist
1. Install Ubuntu 24.04 Server (or Desktop). Enable OpenSSH. Use a bridged or host-only adapter plus NAT.
2. On Windows, generate an SSH key, add it to the VM `~/.ssh/authorized_keys`, then add a VS Code Remote-SSH host entry.
3. Install Docker Engine (apt repo), add your user to the `docker` group (for development only), and verify that `docker run hello-world` works.
4. Install `uv`, Node 22 (via `fnm` or NodeSource), `pnpm`, `make`, `git`.
5. Clone the repo inside the VM (do **not** work over a shared folder: file watching and permissions break).
6. `make bootstrap`: installs deps, starts the DB, runs migrations, creates the admin account.
7. Port-forward 3000/8000 through VS Code to use the browser on Windows.

## 2. Repository layout (monorepo — ADR-001)
```
apps/web/                       Next.js 15 (App Router) + TS + Tailwind + shadcn/ui + Recharts
services/api/                   FastAPI app, worker, rules, agents, governance (one Python package)
services/hostagent/             cg-hostagent (separate Python package, systemd)
packages/contracts/             OpenAPI-generated TS client + shared JSON schemas
policies/                       policy.yaml, attack_map.yaml, guidance/*.md
deploy/                         compose.yaml, systemd/, .env.example, check.sh
scripts/                        scenarios/, eval/, dev helpers
tests/fixtures/                 inspect/, containers/ (compose), trivy/, falco/, llm/, injection/
eval/                           evaluation notebooks / results
docs/                           this documentation
Makefile                        bootstrap, dev, test, lint, scenarios, eval
```

## 3. Key libraries (to be pinned in lockfiles)
| Area | Libraries |
|---|---|
| API | fastapi, uvicorn, pydantic v2, pydantic-settings, sqlalchemy 2 (async) + asyncpg, alembic, argon2-cffi, structlog, sse-starlette |
| Agents | langgraph, langgraph-checkpoint-postgres, langchain-core, langchain-google-genai, langchain-groq |
| Host agent | docker (docker-py), httpx, tenacity |
| Tests | pytest, pytest-asyncio, httpx, testcontainers, respx, coverage |
| Web | next, react, typescript, tailwindcss, shadcn/ui, recharts, @tanstack/react-query, zod, openapi-typescript |
| E2E | @playwright/test |
| Quality | ruff, mypy, eslint, prettier, pre-commit |

## 4. Git workflow
- `main` is always demo-able and protected: PR + 1 review + green CI.
- Branches: `planning` (this docs work), then `feat/<area>-<short>`, `fix/…`, `docs/…`, `chore/…`.
- **Conventional Commits** with the requirement ID: `feat(rules): add CFG-002 docker socket rule [FR-RUL-01]`.
- Squash-merge feature branches. Tag phase gates: `v0.1.0-phase1`, `v0.2.0-phase2`, `v0.3.0-phase3`.
- Never commit `.env`, tokens, the Trivy cache or LLM API keys. `pre-commit` runs `detect-secrets`.

## 5. Coding conventions
- Python: ruff (lint + format), mypy strict on `rules`, `governance`, `ingest`, `hostagent`. No `subprocess(shell=True)` anywhere; Trivy uses an argument list.
- TypeScript: strict mode. The API client is generated from OpenAPI (`packages/contracts`), never hand-written.
- Every module that handles untrusted data documents that it does so in its docstring.
- Config via env vars only. `.env.example` lists every variable with a comment.

## 6. Make targets (planned)
| Target | Does |
|---|---|
| `make bootstrap` | Install deps, start db, migrate, create admin |
| `make dev` | api + worker + web with reload; hostagent in foreground |
| `make test` | All unit, contract, agent (replay) and security tests |
| `make lint` | ruff, mypy, eslint, tsc, prettier --check |
| `make scenarios` | Run TS-01…TS-12 on the VM and write `eval/results` |
| `make eval` | Compute metrics from the results |
| `make deploy` | Build images, compose up, install the systemd unit, run `deploy/check.sh` |
