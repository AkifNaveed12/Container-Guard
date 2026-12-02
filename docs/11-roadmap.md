# 11 — Roadmap, Milestones & Risks

Team: **Akif** (A) = host agent, rules, Trivy/Falco, LangGraph, security tests · **Hamza** (H) = FastAPI, DB, auth, Next.js, audit UI, deployment.
Both: requirements, reviews, integration, evaluation, report, viva.
Cadence: weekly sprint. Sync on Monday (plan) and Friday (demo + merge to `main`). Every PR is reviewed by the other member.

## 1. Week-by-week plan
| Wk | Milestone | Akif | Hamza | Exit check |
|---|---|---|---|---|
| 0 | **Planning** | Threat model, rules, agent docs, ADRs | SRS, data model, API spec, roadmap | Docs reviewed and merged to `main` |
| 1 | **Foundations + spikes** | Ubuntu VM; **Falco modern-eBPF spike**; Trivy offline DB spike; record 12 inspect fixtures | Monorepo skeleton, CI, compose (db/api/web hello), Alembic baseline, auth bootstrap | ADR-007 decided; CI green |
| 2 | **Collector** | Host agent: snapshot, events, reconcile, normalize, redact, buffer | Internal ingest API, inventory tables, host heartbeat | TS-05 (partial) passes |
| 3 | **Rules** | CFG-001..012 + fixtures + policy.yaml | Findings / containers API, workload identity, SSE bus | All rule unit tests green |
| 4 | **Dashboard v1** | Evidence-request channel (`/work` long-poll) in the agent + API | Overview, Containers, Findings screens; login | TS-01..03 visible in UI |
| 5 | **Scanning → Phase 1 gate** | Trivy runner, parser, digest TTL | Scans API + Image Scans screen; jobs table/worker | **Phase 1 gate** (doc 02 §5) |
| 6 | **Cases** | Incident creation rules, dedup | Incidents API + Incident screen (timeline), audit log + hash chain | TS-06 |
| 7 | **LangGraph core** | Graph, state, triage/investigate, tools, budgets, checkpointer | Investigation view (step tracker via SSE), investigate endpoint | Replay run end-to-end |
| 8 | **Knowledge + reports** | ATT&CK loader + map, knowledge node, report validator, record/replay fixtures | Report rendering, evidence links, Settings screen | TS-11 (replay) |
| 9 | **Governance → Phase 2 gate** | plan_response, policy_check, interrupt/resume | Approvals API + approval UI (dry-run, 2-step confirm), Response & Audit screen | **Phase 2 gate**; TS-08, TS-12 |
| 10 | **Runtime** | Falco + sidekick → ingest, dedup, correlation (or replay path) | Runtime Alerts screen, correlation in timeline | TS-06b |
| 11 | **Executor + hardening** | Executor + security suite (doc 09 §8) | Deploy packaging (compose, systemd unit, install guide), Playwright E2E | TS-07, TS-09, TS-10 |
| 12 | **Evaluation → Phase 3 gate** | Metrics runs, baseline-vs-agent | Report charts, demo script, slides | **Phase 3 gate**; final report |

## 2. MVP cut lines (what to drop, in order, if behind)
1. Multi-host readiness → documentation only (already the plan)
2. Benchmark depth → only the rule P/R + authorization suite
3. Executor (pause/unpause) → keep proposals plus dry-run only
4. Live Falco → replay-only ingestion (FR-RT-03)
5. Incident Q&A (FR-AGT-08)
6. Dashboard polish (charts beyond KPI + severity)

**Never cut:** the evidence-cited reports, the approval gate, the audit log, or the 12 rules with fixtures.

## 3. Phase gate checklists
**Phase 1 (end of Wk 5)**
- [ ] A new container is discovered and evaluated, with findings shown in the UI
- [ ] A Trivy scan is stored; integrity diff passes
- [ ] Restarting the stack loses no data; inventory converges
- [ ] Phase-1 API contract tests pass; CI green

**Phase 2 (end of Wk 9)**
- [ ] Investigation runs live **and** in replay; every fact is cited
- [ ] A proposal pauses at the interrupt; approve and reject are audited
- [ ] Injection fixture passes; budgets produce a partial report
- [ ] Unapproved actions cannot reach the executor

**Phase 3 (end of Wk 12)**
- [ ] A Falco alert (live or replay) reaches an incident
- [ ] Executor pause is verified; the security matrix shows 0 bypasses
- [ ] Evaluation report with the metrics from doc 10

## 4. Risk register
| ID | Risk | Likelihood | Impact | Mitigation | Owner | Trigger |
|---|---|---|---|---|---|---|
| R1 | Falco driver incompatible with the VM kernel | M | M | Wk-1 spike; modern eBPF on Ubuntu 24.04; replay fallback | A | Spike fails |
| R2 | LLM free-tier quota or outage during the demo | H | H | Replay mode, provider fallback, daily cap | A | 429s in testing |
| R3 | Scope overrun (2 people, 12 weeks) | H | H | Cut lines §2; phase gates; weekly demo | Both | A gate misses by > 3 days |
| R4 | Docker socket privilege misuse | L | H | ADR-003; systemd hardening; NFR-04 check | A | — |
| R5 | Trivy DB drift changes demo results | M | L | Pinned offline DB; record DB timestamp | A | — |
| R6 | False positives erode trust | M | M | Context modifiers, exceptions, advisory status | A | Fixture failures |
| R7 | Integration friction between halves | M | M | API contract (doc 06) first; contract tests; fixtures shared | H | Broken main |
| R8 | VM resources (Next.js + Postgres + Falco + Trivy) | M | M | 4 vCPU / 8 GB minimum; Trivy runs serialized | Both | OOM |
| R9 | LangGraph API changes | L | M | Pin versions; thin wrapper | A | Upgrade |

## 5. Definition of Done (every PR)
- Linked requirement ID(s) in the PR description
- Tests added or updated; CI green
- Types pass (mypy / tsc)
- Docs updated if a contract changed (doc 06 / 05 / 07)
- Reviewed by the other team member
- No secrets in the diff; `.env.example` updated if config changed
