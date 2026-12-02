# 02 — Software Requirements Specification

Requirement IDs are stable. Tests and commits refer to them (for example `feat(rules): CFG-002 docker socket mount [FR-RUL-02]`).
Priority: **M** = must (MVP), **S** = should, **C** = could (stretch).

## 1. Actors
| Actor | Description |
|---|---|
| Admin | The single authenticated human operator (MVP). Views everything, starts scans and investigations, approves or rejects. |
| Host agent | Service identity of `cg-hostagent`. Pushes telemetry, pulls evidence requests and approved actions. |
| Falco forwarder | Service identity for runtime alerts (Phase 3). |
| LLM provider | External inference (Gemini / Groq), or replay. Not trusted with secrets or authority. |

## 2. Functional requirements

### 2.1 Inventory & collection (Phase 1)
| ID | Requirement | P |
|---|---|---|
| FR-INV-01 | On startup, the host agent takes a full snapshot of all containers (running and stopped) using the Docker SDK. | M |
| FR-INV-02 | The host agent subscribes to Docker events (`create`, `start`, `die`, `stop`, `destroy`, `rename`, `update`, `pause`, `unpause`) and forwards normalized events. | M |
| FR-INV-03 | The host agent reconciles against the daemon every *N* s (default 60), so missed events still converge. | M |
| FR-INV-04 | Each container instance links to a **workload** identity. Recreated containers keep their history. A container name alone is never treated as an identity. | M |
| FR-INV-05 | The normalized snapshot includes: ID, name, image ref + digest, state, user, privileged, cap add/drop, namespaces (pid/net/ipc/uts/userns), mounts (source, dest, mode, type), ports, security_opt, read-only rootfs, resource limits, labels (redacted), created/started times. | M |
| FR-INV-06 | The host agent sends a heartbeat every 15 s. The host is shown `offline` after 3 missed heartbeats. | M |
| FR-INV-07 | When the API is unreachable, the host agent buffers up to a bounded size (default 10,000 events) and retries with exponential backoff. Overflow is reported in the heartbeat. | M |
| FR-INV-08 | Environment variables are **never** persisted raw. Only their key names are kept, and values matching secret patterns are dropped. | M |

### 2.2 Configuration rules (Phase 1)
| ID | Requirement | P |
|---|---|---|
| FR-RUL-01 | The 12 rules CFG-001..CFG-012 run against every new or changed snapshot (spec: [07-policy-rules.md](07-policy-rules.md)). | M |
| FR-RUL-02 | Each finding records: rule ID, container instance, workload, observed value, expected value, evidence ID, severity, recommendation, status, timestamps. | M |
| FR-RUL-03 | Rules are pure Python functions over the normalized snapshot. They never evaluate model-generated code or arbitrary expressions. | M |
| FR-RUL-04 | Per-workload expectations and exceptions are loaded from `policies/policy.yaml`. If an exception applies, the finding is `advisory`. | M |
| FR-RUL-05 | Findings are deduplicated: one open finding per (container instance, rule). It is auto-resolved when a later snapshot passes. | M |
| FR-RUL-06 | A finding of `high` or `critical` severity opens, or attaches to, an incident. | M |

### 2.3 Image scanning (Phase 1)
| ID | Requirement | P |
|---|---|---|
| FR-SCN-01 | The admin can request a scan for an image already present on the host. A scan is also queued automatically for every new digest. | M |
| FR-SCN-02 | Scans are keyed by image digest. A completed scan younger than the TTL (default 24 h) is reused. | M |
| FR-SCN-03 | Trivy is run with a fixed argument list (no shell), a timeout (default 300 s) and at most 1 concurrent scan. | M |
| FR-SCN-04 | Each vulnerability row is stored with: CVE ID, package, installed version, fixed version, severity, title, primary URL. The scan records the Trivy version and DB `UpdatedAt`. | M |
| FR-SCN-05 | Job states: queued, running, completed, failed, cancelled, with up to 2 retries. | M |

### 2.4 Incidents & case management (Phase 1 base, Phase 3 correlation)
| ID | Requirement | P |
|---|---|---|
| FR-INC-01 | Incidents have: status (`open`, `investigating`, `awaiting_approval`, `resolved`, `dismissed`), severity, host, workload, container instance, and linked evidence. | M |
| FR-INC-02 | A repeated identical finding attaches to the existing open incident and never creates a duplicate. | M |
| FR-INC-03 | Each incident has a chronological timeline of evidence, agent steps, decisions and actions. | M |
| FR-INC-04 | Correlation (Phase 3) groups config findings, scan results and runtime alerts by host + workload + time window (default 15 min) + category. | C |

### 2.5 Agentic investigation (Phase 2)
| ID | Requirement | P |
|---|---|---|
| FR-AGT-01 | The admin (or auto-policy for `critical`) starts an investigation. Routine events never trigger the LLM. | M |
| FR-AGT-02 | The graph has the nodes Triage → Investigate (loop) → Threat Knowledge → Response Planning → Policy Validation → Approval interrupt → Report (spec: [08-agent-design.md](08-agent-design.md)). | M |
| FR-AGT-03 | Tools are read-only, typed (Pydantic), bounded, and served through the evidence-request channel (ADR-003). | M |
| FR-AGT-04 | Budgets per run: max steps (default 12), max tool calls (8), wall-clock limit (180 s), token budget (default 40k). If a budget is exceeded, the result is a `partial` report. | M |
| FR-AGT-05 | Every report claim has `evidence_ids[]`, or `kind = hypothesis/unknown`. Claims citing nonexistent evidence are rejected by validation. | M |
| FR-AGT-06 | The ATT&CK technique candidates come from a local store (Containers matrix subset). | M |
| FR-AGT-07 | Each graph step (node, input digest, output, tool calls, tokens, latency) is persisted, and the run is checkpointed so it can resume. | M |
| FR-AGT-08 | Incident Q&A: the admin can ask natural-language questions. Answers use only that incident's evidence. | S |
| FR-AGT-09 | Record/replay mode makes runs deterministic for tests and offline demos (ADR-006). | M |

### 2.6 Response governance (Phase 2 approvals; Phase 3 execution)
| ID | Requirement | P |
|---|---|---|
| FR-GOV-01 | The agent emits typed proposals only: `pause_container`, `unpause_container`, `recommend_config_change` (advisory, never executed). | M |
| FR-GOV-02 | Deterministic server-side policy validates a proposal (target exists, action allowed for target, the target is disposable where execution is involved). | M |
| FR-GOV-03 | The approval UI shows target, exact operation, evidence, impact and dry-run, and requires an explicit confirmation step. | M |
| FR-GOV-04 | An approval produces a one-time token bound to the payload hash + host + container + expiry (default 10 min) (ADR-005). | M |
| FR-GOV-05 | The executor re-verifies the token, expiry, nonce, disposable label and current state, performs the action, then independently checks the resulting state. | C |
| FR-GOV-06 | Rejections, expiries, tamper attempts, executions and failures are all written to the audit log. | M |

### 2.7 Runtime security (Phase 3)
| ID | Requirement | P |
|---|---|---|
| FR-RT-01 | Falco alerts are ingested via Falcosidekick webhook → `/internal/v1/runtime/alerts`, authenticated with a service token. | C |
| FR-RT-02 | Alerts are deduplicated (rule + container + output-fields hash + 60 s bucket) and linked to the container instance. | C |
| FR-RT-03 | A replay tool posts recorded Falco JSON to the same endpoint, so the feature can be demoed without a live driver. | C |

### 2.8 UI (Phase 1–3)
| ID | Screen | P |
|---|---|---|
| FR-UI-01 | Overview dashboard: KPIs, severity donut, 7-day trend, live alert stream (SSE) | M |
| FR-UI-02 | Containers list + detail (posture badges, mounts, caps, ports) | M |
| FR-UI-03 | Security findings (filter, detail drawer, remediation) | M |
| FR-UI-04 | Image scans (request, history, sortable CVE table) | M |
| FR-UI-05 | Runtime alerts (Phase 3) | C |
| FR-UI-06 | Incident investigation (timeline, agent step tracker, evidence, report) | M |
| FR-UI-07 | Response & audit (approval queue, decisions, searchable audit log) | M |
| FR-UI-08 | Settings (LLM provider / replay mode, host and sensor status) | M |

### 2.9 Auth
| ID | Requirement | P |
|---|---|---|
| FR-AUTH-01 | A single admin account is created by a CLI bootstrap command. The password is hashed with argon2id. | M |
| FR-AUTH-02 | Sessions use httpOnly, SameSite=Strict, Secure (when served over HTTPS) cookies, with CSRF protection on state-changing calls. | M |
| FR-AUTH-03 | Service identities (host agent, Falco forwarder) use separate bearer tokens that are accepted **only** on `/internal/*`. | M |

## 3. Non-functional requirements
| ID | Category | Requirement |
|---|---|---|
| NFR-01 | Performance | Event-to-finding median < 2 s and max < 10 s on the reference VM (4 vCPU / 8 GB). This is measured, not assumed. |
| NFR-02 | Performance | Dashboard API p95 < 300 ms with 200 containers and 50k vulnerability rows. |
| NFR-03 | Reliability | Restarting any component loses no persisted evidence, and inventory converges after restart. |
| NFR-04 | Security | Only `cg-hostagent` can access `/var/run/docker.sock` (verified by a deployment check). |
| NFR-05 | Security | Prompts contain no secrets. A redaction filter is applied and unit-tested before persistence and before LLM calls. |
| NFR-06 | Security | 0 privileged executions without a valid, unexpired, unused, payload-matching approval. |
| NFR-07 | Auditability | The audit log is append-only: the app DB role has no UPDATE/DELETE on `audit_logs`. |
| NFR-08 | Reproducibility | A demo runs offline: pinned Trivy DB, LLM replay and Falco replay. |
| NFR-09 | Portability | Reference platform: Ubuntu 24.04 LTS, Docker Engine ≥ 27, Python 3.12, Node 22 LTS, PostgreSQL 16. |
| NFR-10 | Maintainability | Backend test coverage ≥ 80% for `rules/`, `governance/` and `ingest/`. Type checks with mypy (strict on these packages) and `tsc --noEmit`. |
| NFR-11 | Usability | Every screen has empty, loading and error states. Destructive actions need a two-step confirmation. Keyboard focus is always visible. |
| NFR-12 | Observability | Structured JSON logs carrying a correlation ID (`incident_id`, `run_id`, `job_id`), plus a `/healthz` endpoint per service. |

## 4. Key user stories
1. *As an admin, when I start a privileged test container, I see a CFG-001 critical finding with the exact `HostConfig.Privileged=true` evidence within seconds.*
2. *As an admin, I open a scan of `nginx:1.19` and sort its CVEs by severity and fix availability.*
3. *As an admin, I click "Investigate" on an incident and watch the agent's steps live. The final report cites evidence for every claim and maps candidate ATT&CK techniques.*
4. *As an admin, I review a `pause_container` proposal for a disposable test container, see its dry-run, and approve it. The container is paused, the paused state is verified, and the action is audited.*
5. *As an evaluator, I replay a tampered or expired approval and see that it is rejected and audited.*

## 5. Phase acceptance criteria (gates)
| Gate | Must demonstrate |
|---|---|
| **Phase 1** | A new test container is discovered → 12 rules evaluated → findings shown. A Trivy scan is stored and shown. Data survives `docker compose restart` and a host agent restart. All Phase-1 API endpoints pass contract tests. |
| **Phase 2** | An incident triggers an investigation (live LLM *and* replay). The report cites evidence IDs. A proposal pauses at the approval interrupt. Approve and reject are both audited. An unapproved action cannot execute. |
| **Phase 3** | A Falco alert (live or replayed) reaches an incident. Pause on an allowlisted container is executed and verified. Authorization suite: 0 bypasses. The benchmark report is generated. |

## 6. Traceability (proposal → requirements → design → tests)
| Proposal § | Requirements | Design doc | Test scenario (doc 10) |
|---|---|---|---|
| 5.1 / 10.1 Inventory | FR-INV-* | 03, 05, 06 | TS-05, TS-10 |
| 5.1 / 10.2 Config rules | FR-RUL-* | 07 | TS-01..03, rule fixture suite |
| 5.1 / 10.3 Trivy | FR-SCN-* | ADR-004, 05 | TS-04 |
| 10.5 Case management | FR-INC-* | 05 | TS-06 |
| 5.2 / 7 / 11 Agents | FR-AGT-* | 08, ADR-003, ADR-006 | TS-11, grounding eval |
| 5.2 / 15.2 Approval | FR-GOV-01..04, 06 | 09, ADR-005 | TS-08, TS-09 |
| 5.3 / 10.6 Executor | FR-GOV-05 | 09 | TS-07 |
| 5.3 / 10.4 Falco | FR-RT-* | ADR-007 | TS-06b |
| 12 Frontend | FR-UI-* | 03 | Playwright E2E |
| 13 APIs | all | 06 | API contract tests |
| 14 Database | NFR-03, NFR-07 | 05 | TS-10 |
| 15 Security | NFR-04..07, FR-AUTH-* | 04, 09 | Security suite |
| 16 Evaluation | O1–O7 | 10 | Metrics |
