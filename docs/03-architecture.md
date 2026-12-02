# 03 — Architecture

## 1. System context
```mermaid
flowchart TB
  admin([Admin — browser])
  llm[(LLM provider<br/>Gemini / Groq / Replay)]
  subgraph Host["Ubuntu 24.04 host"]
    docker[[Docker Engine]]
    falco[[Falco — Phase 3]]
    cg[ContainerGuard]
  end
  admin -- HTTPS / SSE --> cg
  cg -- redacted, minimal evidence --> llm
  cg -- via host agent only --> docker
  falco -- alerts --> cg
```

## 2. Containers (C4 level 2) and trust zones
```mermaid
flowchart LR
  subgraph Z0["Zone 0 — Browser (untrusted)"]
    web_ui[Next.js UI]
  end
  subgraph Z1["Zone 1 — Application (Docker Compose, unprivileged, NO docker.sock)"]
    web[web: Next.js server]
    api[api: FastAPI]
    worker[worker: jobs + LangGraph]
    db[(db: PostgreSQL 16)]
    fsk[falcosidekick — P3]
  end
  subgraph Z2["Zone 2 — Privileged host (systemd)"]
    ha[cg-hostagent<br/>collector · evidence handler<br/>trivy runner · executor]
    sock[[/var/run/docker.sock]]
    trivy[[trivy binary + pinned DB]]
    falco[[falco — P3]]
  end
  web_ui --> web --> api
  api <--> db
  worker <--> db
  ha -- push: snapshots, events, heartbeat, scan results --> api
  ha -- pull: evidence requests, approved actions --> api
  ha --> sock
  ha --> trivy
  falco --> fsk --> api
  worker -- HTTPS --> LLM[(LLM)]
```

### Component responsibilities
| Component | Runs as | Responsibilities | Must never |
|---|---|---|---|
| `web` | Compose, non-root | SSR/CSR UI, proxies `/api` to `api` | Talk to Docker, Trivy or the host shell |
| `api` | Compose, non-root | Auth, public + internal REST, SSE, rule evaluation on ingest, incident service, approval decisions | Mount docker.sock; execute host commands |
| `worker` | Compose, non-root | Polls `jobs`; runs LangGraph investigations; enqueues evidence requests; runs scheduled tasks (TTL, expiry) | Mount docker.sock; call the Docker SDK |
| `db` | Compose | Persistence + LangGraph checkpoints | Be exposed outside the Compose network (only port-forwarded to localhost in dev) |
| `cg-hostagent` | systemd, member of the `docker` group, hardened unit | The **only** Docker client. Snapshot / events / reconcile; serves allowlisted read queries; runs Trivy; runs the executor | Accept inbound connections (it is a client only); run arbitrary commands |
| Falco + sidekick | systemd / Compose | Runtime detection → webhook | — |

**Why a separate host agent?** Read-only access to the Docker socket does not exist: any socket access is effectively root. Concentrating it in one small, outbound-only, auditable process limits the blast radius (ADR-003).

## 3. Internal module layout
```
services/api/containerguard/
  core/          config, logging, db session, security (auth, CSRF, tokens)
  ingest/        internal endpoints, schema validation, dedup, buffering contract
  inventory/     hosts, workloads, container instances
  rules/         engine.py, cfg_001..cfg_012.py, policy.yaml loader
  scans/         scan jobs, trivy JSON parser, vulnerability store
  incidents/     incident service, evidence, timeline, correlation (P3)
  agents/        graph.py, state.py, nodes/, tools/, llm/ (provider+replay), knowledge/
  governance/    proposals, policy validation, approval tokens, audit
  jobs/          queue (SKIP LOCKED), worker loop, scheduler
  api/v1/        routers (public)
  api/internal/  routers (service identities)
  sse/           event bus (Postgres LISTEN/NOTIFY) → SSE
services/hostagent/cg_hostagent/
  main.py        supervisor (asyncio tasks)
  collector/     snapshot, events, reconcile, normalize, redact
  evidence/      allowlisted read query handlers
  scanner/       trivy runner
  executor/      token verify, pause/unpause, post-verify
  transport/     API client, bounded buffer, backoff
```

## 4. Key flows

### 4.1 Detection (Phase 1)
```mermaid
sequenceDiagram
  participant D as Docker Engine
  participant H as cg-hostagent
  participant A as api
  participant DB as PostgreSQL
  participant UI as Browser (SSE)
  D->>H: event start(container X)
  H->>D: inspect X
  H->>H: normalize + redact + dedup key
  H->>A: POST /internal/v1/collector/events (+snapshot)
  A->>A: validate schema, host identity, timestamp skew
  A->>DB: upsert workload/instance, insert evidence (snapshot)
  A->>A: rules.evaluate(snapshot) → findings
  A->>DB: upsert findings; open/attach incident if ≥ high
  A->>DB: NOTIFY cg_events
  A-->>UI: SSE finding.created / incident.updated
  A->>DB: enqueue scan job if new digest
```

### 4.2 Evidence request (agent tool → host agent) — ADR-003
```mermaid
sequenceDiagram
  participant W as worker (LangGraph tool)
  participant DB as PostgreSQL
  participant H as cg-hostagent
  participant A as api
  W->>DB: INSERT evidence_requests(kind=processes, container_id, status=pending)
  loop long-poll ≤ 25 s
    H->>A: GET /internal/v1/hostagent/work?wait=25
  end
  A-->>H: [request R]
  H->>H: validate kind ∈ allowlist, container belongs to host
  H->>H: docker top / inspect (bounded output)
  H->>A: POST /internal/v1/hostagent/evidence-requests/R/result
  A->>DB: insert evidence(E), request.status=done, NOTIFY
  W->>DB: await R (timeout 20 s) → returns E to graph
```
If the host agent is offline, the tool returns `unavailable`. The agent records an evidence gap and does not stall.

### 4.3 Investigation & approval (Phase 2)
```mermaid
sequenceDiagram
  participant UI as Admin
  participant A as api
  participant W as worker
  participant G as LangGraph
  UI->>A: POST /incidents/{id}/investigate
  A->>W: job(investigate)
  W->>G: invoke(thread_id=run_id)
  G->>G: triage → investigate loop → knowledge → plan → policy check
  G-->>W: interrupt(approval_request)
  W->>A: proposal persisted, status awaiting_approval (SSE)
  UI->>A: POST /approvals/{id}/decision {approve}
  A->>A: mint approval token (HMAC, payload-bound, 10 min)
  A->>W: job(resume, decision)
  W->>G: Command(resume=decision) → report node
```

### 4.4 Execution (Phase 3) — ADR-005
```mermaid
sequenceDiagram
  participant H as cg-hostagent executor
  participant A as api
  participant D as Docker
  H->>A: GET /internal/v1/hostagent/work?wait=25
  A-->>H: action + token
  H->>H: verify HMAC, expiry, nonce unused, payload hash, host, label disposable
  H->>D: inspect (state precondition)
  H->>D: pause
  H->>D: inspect (verify Paused=true)
  H->>A: POST /internal/v1/hostagent/actions/{id}/result (consumes nonce)
  A->>A: audit + incident timeline + SSE
```

## 5. Deployment
| Artifact | Path | Notes |
|---|---|---|
| Compose | `deploy/compose.yaml` | `web`, `api`, `worker`, `db`, (`falcosidekick`). The API is bound to `127.0.0.1:8000` and the web to `127.0.0.1:3000`. A reverse proxy is optional. |
| Host agent unit | `deploy/systemd/cg-hostagent.service` | `User=cg-hostagent`, `SupplementaryGroups=docker`, `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `ReadWritePaths=/var/lib/cg-hostagent`, `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6` |
| Env | `deploy/.env.example`, `/etc/cg-hostagent/config.toml` | Secrets: DB password, session secret, approval HMAC key (shared api↔hostagent), host agent token, LLM API key |
| Trivy | `/usr/local/bin/trivy` + `/var/lib/cg-hostagent/trivy-cache` | DB refreshed only by an explicit `cg-hostagent trivy-update` |

**Approval HMAC key ownership.** The key is held by `api` (to mint tokens) and `cg-hostagent` (to verify them). The `worker` (LLM code) never receives it, so the agent layer cannot forge approvals.

## 6. Cross-cutting concerns
- **Time:** UTC everywhere. Sensor timestamps are kept as `observed_at`, server time as `received_at`. Requests with clock skew over 5 min are rejected.
- **IDs:** UUIDv7 for internal rows. Human-friendly display IDs (`INC-1042`, `EVD-…`) come from sequences.
- **Live updates:** Postgres `LISTEN/NOTIFY` → api SSE fan-out. No extra broker.
- **Config:** pydantic-settings, 12-factor env vars.
- **Logging:** structlog JSON with `request_id`, `incident_id`, `run_id`.
