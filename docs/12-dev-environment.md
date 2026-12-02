# 12 — Development Environment & Conventions

## 1. Reference environment
| Item | Version / spec |
|---|---|
| Host for dev & demo | **Ubuntu 24.04 LTS in Oracle VirtualBox**, 4 vCPU, 8 GB RAM (12 GB preferred), 60 GB disk. **All development happens inside the VM** (code, Claude Code, Docker, tests). |
| Kernel | Stock 6.8+ (needed for Falco modern eBPF; see ADR-007). Check with `uname -r`. |
| Docker Engine | ≥ 27 from the official Docker apt repo (not snap) |
| Python | 3.12 managed with `uv` |
| Node.js | 22 LTS with `pnpm` |
| PostgreSQL | 16 (container) |
| Trivy | pinned version, installed to `/usr/local/bin` |
| Falco | pinned version, `modern_ebpf` driver (Phase 3) |
| Editor | VS Code (or any editor) running **inside the Ubuntu VM**. Optional: VS Code Remote-SSH from Windows via a VirtualBox NAT port-forward (host 2222 → guest 22). |
| AI assistant | Claude Code installed inside the VM, run from the repo root |

### VirtualBox VM settings
| Setting | Value | Why |
|---|---|---|
| System → Processor | ≥ 4 CPUs | Next.js + Postgres + Trivy + Falco |
| System → Memory | ≥ 8192 MB | Same |
| Storage | ≥ 60 GB dynamically allocated | Docker images + Trivy DB |
| Network | Adapter 1: NAT (internet). Optional port forwards: 2222→22 (SSH) | Isolated from the LAN; the dashboard stays local to the VM |
| Guest Additions | Installed | Shared clipboard, screen resizing |
| Shared folders | **Not** used for the repo | File watching, permissions and symlinks break; clone inside the VM instead |
| Snapshots | Take one after base setup, and before Falco install | Fast rollback if the driver install misbehaves |

Falco's modern eBPF probe works inside a VirtualBox guest because it runs against the **guest** kernel. Nested virtualization is not needed.

### VM setup checklist (inside Ubuntu)
1. `sudo apt update && sudo apt upgrade -y && sudo apt install -y git make curl build-essential ca-certificates`
2. Install Docker Engine from the official apt repo (not snap). Then `sudo usermod -aG docker $USER` (for development only), log out and back in, and verify that `docker run hello-world` works.
3. Install `uv` (Python 3.12), Node 22 LTS (via `fnm` or NodeSource) and `pnpm`.
4. Configure Git: `git config --global user.name …`, `user.email …`, `core.autocrlf input`. Authenticate to GitHub (`gh auth login` or an SSH key).
5. Clone: `git clone https://github.com/AkifNaveed12/Container-Guard.git && cd Container-Guard && git checkout planning`.
6. Install Claude Code inside the VM and run it from the repo root.
7. Later (Week 1): `make bootstrap` installs deps, starts the DB, runs migrations and creates the admin account. The dashboard is then at `http://localhost:3000` in the VM's browser.

### Line endings
The repo enforces LF via `.gitattributes`. Shell scripts, systemd units and Dockerfiles break with CRLF, so never commit from Windows with `core.autocrlf=true` unless `.gitattributes` is present.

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
