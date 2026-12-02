# 06 — API Specification

FastAPI generates the authoritative OpenAPI document at `/api/openapi.json`. This doc is the design contract that the implementation must match. Contract tests assert the shapes defined here.

## 1. Conventions
- Base paths: public `/api/v1`, internal `/internal/v1`. Internal routes reject session cookies; public routes reject service tokens.
- JSON uses `snake_case`. Timestamps are ISO-8601 UTC (`Z`). IDs are UUIDs, and `display_id` is used for humans.
- Pagination: `?limit=50&cursor=<opaque>` → `{ "items": [...], "next_cursor": "…" | null }`. Maximum limit 200.
- Filtering: explicit query params only (e.g. `severity=critical,high&status=open`).
- Mutating public calls require the `X-CSRF-Token` header.

### Error model (RFC 9457 problem+json)
```json
{ "type": "https://containerguard.local/errors/validation",
  "title": "Validation failed", "status": 422,
  "detail": "limit must be ≤ 200",
  "errors": [{"loc": ["query","limit"], "msg": "…"}],
  "request_id": "01J…" }
```
| Status | When |
|---|---|
| 400 / 422 | Malformed / invalid input. No side effects. |
| 401 / 403 | Missing / insufficient identity |
| 404 | Unknown resource |
| 409 | State conflict (e.g. the target changed, approval already decided, investigation already running) |
| 413 | Ingest payload too large (> 1 MiB) |
| 429 | Rate limited |
| 503 | Dependency unavailable (host agent offline for live evidence, LLM unavailable) |

## 2. Auth
| Method | Path | Body → Response |
|---|---|---|
| POST | `/api/v1/auth/login` | `{username, password}` → 204 + session cookie + `csrf_token` cookie |
| POST | `/api/v1/auth/logout` | → 204 |
| GET | `/api/v1/auth/me` | → `{id, username}` |

## 3. Public API
| # | Method / path | Phase | Request | Response (200) |
|---|---|---|---|---|
| 1 | GET `/hosts` | 1 | — | `[{id, hostname, status, last_heartbeat_at, agent_version, docker_version, kernel, buffer_overflow_count}]` |
| 2 | GET `/containers` | 1 | `state, workload_id, severity, q, limit, cursor` | page of `{id, docker_id, name, workload:{id,display_name}, image:{digest,repo_tags}, state, open_findings_by_severity, last_scan:{id,summary}, is_disposable}` |
| 3 | GET `/containers/{id}` | 1 | — | `{…list fields, snapshot:{normalized fields}, snapshot_evidence_id, history:[instance ids of same workload]}` |
| 4 | GET `/containers/{id}/findings` | 1 | `status` | `[Finding]` |
| 5 | GET `/findings` | 1 | `rule_id, severity, status, limit, cursor` | page of `Finding` |
| 6 | POST `/scans` | 1 | `{image_id}` or `{container_id}` | 202 `{scan_id, status:"queued", reused:false}`. If a fresh scan exists: 200 `{scan_id, reused:true}` |
| 7 | GET `/scans` | 1 | `image_id, status` | page of `ScanSummary` |
| 8 | GET `/scans/{id}` | 1 | — | `{id, image, status, trivy_version, db_updated_at, summary, started_at, finished_at, error}` |
| 9 | GET `/scans/{id}/vulnerabilities` | 1 | `severity, has_fix, q, sort, limit, cursor` | page of `{vuln_id, pkg_name, installed_version, fixed_version, severity, title, primary_url}` |
| 10 | GET `/incidents` | 1 | `status, severity, workload_id` | page of `IncidentSummary` |
| 11 | GET `/incidents/{id}` | 1 | — | `{…summary, findings:[…], evidence:[EvidenceRef], timeline:[TimelineItem], investigations:[…]}` |
| 12 | PATCH `/incidents/{id}` | 1 | `{status: "resolved"\|"dismissed", note}` | Incident (audited) |
| 13 | POST `/incidents/{id}/investigate` | 2 | `{mode?: "live"\|"replay", question?}` | 202 `{investigation_id}`; 409 if one is already running |
| 14 | GET `/investigations/{id}` | 2 | — | `{id, status, steps:[AgentStep], report?:Report, budgets:{…}, llm_mode, provider, model}` |
| 15 | POST `/investigations/{id}/ask` | 2 (S) | `{question}` | `{answer, claims:[Claim]}` |
| 16 | GET `/approvals` | 2 | `status=pending\|decided` | page of `{id, proposal:Proposal, incident_ref, created_at, expires_at?}` |
| 17 | POST `/approvals/{id}/decision` | 2 | `{decision:"approve"\|"reject", confirm_target_docker_id, reason?}` | `{approval_id, decision, expires_at?}`. 409 if the target changed or a decision already exists; 422 if `confirm_target_docker_id` does not match |
| 18 | GET `/runtime-events` | 3 | `rule, container_id, since` | page of RuntimeEvent |
| 19 | GET `/audit-logs` | 2 | `actor_type, action, target_id, since, until` | page of AuditEntry |
| 20 | GET `/evidence/{id}` | 1 | — | `{id, display_id, kind, source, observed_at, payload}` |
| 21 | GET `/stats/overview` | 1 | — | KPI counts + `severity_breakdown` + `trend_7d` (computed server-side only) |
| 22 | GET `/settings` / PUT `/settings` | 2 | `{llm_provider, llm_mode, auto_investigate_critical}` | Settings (audited) |
| 23 | GET `/events/stream` | 1 | SSE | see §5 |

The two-field confirmation (`confirm_target_docker_id`) implements "never triggered by a single ambiguous click".

### Shared schemas (abridged)
```jsonc
// Finding
{ "id": "…", "rule_id": "CFG-002", "severity": "critical", "status": "open",
  "container_id": "…", "workload_id": "…",
  "observed": {"mount_source": "/var/run/docker.sock", "rw": true},
  "expected": {"docker_sock_mounted": false},
  "evidence_id": "…", "recommendation": "…", "first_seen_at": "…", "last_seen_at": "…" }

// Report (investigation output)
{ "summary": "…", "risk": {"level": "high", "rationale": "…"},
  "claims": [{"text": "…", "kind": "fact|hypothesis|unknown", "evidence_ids": ["…"]}],
  "techniques": [{"technique_id": "T1611", "confidence": "medium", "evidence_ids": ["…"]}],
  "evidence_gaps": ["…"], "proposals": ["proposal_id"], "limitations": ["…"],
  "completeness": "complete|partial" }

// Proposal
{ "id": "…", "action": "pause_container", "target": {"container_id": "…", "docker_id": "…", "name": "…"},
  "params": {}, "rationale": "…", "evidence_ids": ["…"], "impact": "…",
  "dry_run": {"would_call": "container.pause", "precondition": {"state": "running"}, "expected_post": {"state": "paused"}},
  "policy_result": "allowed", "policy_reasons": [], "status": "pending" }
```

## 4. Internal API (service identities)
Auth: `Authorization: Bearer <token>`. The token maps to `host_id` (or `falco_forwarder`).
Body limit 1 MiB, rate limit 50 req/s per host, `observed_at` skew limit ±5 min.

| Method / path | Caller | Purpose |
|---|---|---|
| POST `/internal/v1/hostagent/heartbeat` | hostagent | `{agent_version, docker_version, kernel, buffer_depth, overflow_count}` |
| POST `/internal/v1/hostagent/snapshots` | hostagent | Full inventory: `{snapshot_id, observed_at, containers:[NormalizedContainer], images:[…], complete:true}`. The server marks instances absent from a complete snapshot as removed. |
| POST `/internal/v1/hostagent/events` | hostagent | Batch ≤ 500: `[{dedup_key, observed_at, action, docker_id, snapshot?:NormalizedContainer}]`. Idempotent on `dedup_key`. |
| GET `/internal/v1/hostagent/work?wait=25` | hostagent | Long-poll. Returns `{evidence_requests:[…], scan_jobs:[…], actions:[…]}`, each leased for 60 s |
| POST `/internal/v1/hostagent/evidence-requests/{id}/result` | hostagent | `{status, payload?, error?}` |
| POST `/internal/v1/hostagent/scans/{id}/result` | hostagent | `{status, trivy_version, db_updated_at, report (gz+b64) | error}` |
| POST `/internal/v1/hostagent/actions/{id}/result` | hostagent | `{status, pre_state, post_state, verified, error?}` |
| POST `/internal/v1/runtime/alerts` | falco forwarder | Falcosidekick webhook JSON (P3) |

### Evidence-request kinds (closed enum)
| kind | Params | Docker call | Bounds |
|---|---|---|---|
| `inspect` | — | `container.attrs` → normalized | Redacted |
| `mounts` | — | from inspect | — |
| `processes` | — | `container.top(ps_args="-eo pid,ppid,user,comm,args")` | ≤ 200 rows, args truncated to 256 chars |
| `network` | — | inspect NetworkSettings + port map | — |
| `stats` | — | `container.stats(stream=False)` | one sample |
| `recent_events` | `lookback_s ≤ 3600` | served from the agent's local ring buffer | ≤ 100 |

Logs are **not** an evidence kind in the MVP. That reduces both the secret-leakage and prompt-injection surface.

## 5. SSE stream `/api/v1/events/stream`
Event names: `host.status`, `container.updated`, `finding.created`, `finding.resolved`, `scan.updated`, `incident.created`, `incident.updated`, `investigation.step`, `investigation.updated`, `approval.created`, `approval.decided`, `action.executed`, `runtime.alert`.
Payload: `{ "id": "…", "type": "…", "at": "…", "ref": {...minimal ids...} }`. The client then refetches the full resource, so the stream never carries sensitive payloads. `Last-Event-ID` resume is supported for 5 min.
