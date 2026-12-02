# 05 — Data Model

PostgreSQL 16, SQLAlchemy 2.x, Alembic migrations. All timestamps are `timestamptz` in UTC. Primary keys are UUIDv7 unless noted otherwise.

## 1. ER overview
```mermaid
erDiagram
  HOSTS ||--o{ WORKLOADS : has
  WORKLOADS ||--o{ CONTAINER_INSTANCES : "realized by"
  HOSTS ||--o{ CONTAINER_INSTANCES : runs
  IMAGES ||--o{ CONTAINER_INSTANCES : "used by"
  IMAGES ||--o{ IMAGE_SCANS : scanned
  IMAGE_SCANS ||--o{ VULNERABILITIES : contains
  CONTAINER_INSTANCES ||--o{ EVIDENCE : about
  CONTAINER_INSTANCES ||--o{ FINDINGS : has
  CONTAINER_INSTANCES ||--o{ RUNTIME_EVENTS : has
  INCIDENTS ||--o{ INCIDENT_EVIDENCE : links
  EVIDENCE ||--o{ INCIDENT_EVIDENCE : linked
  INCIDENTS ||--o{ INCIDENT_FINDINGS : links
  FINDINGS ||--o{ INCIDENT_FINDINGS : linked
  INCIDENTS ||--o{ INVESTIGATIONS : investigated
  INVESTIGATIONS ||--o{ AGENT_STEPS : has
  INVESTIGATIONS ||--o{ EVIDENCE_REQUESTS : issues
  INVESTIGATIONS ||--o{ RESPONSE_PROPOSALS : proposes
  RESPONSE_PROPOSALS ||--o| APPROVALS : decided
  APPROVALS ||--o| ACTION_EXECUTIONS : executed
  USERS ||--o{ APPROVALS : decides
  ATTACK_TECHNIQUES ||--o{ INVESTIGATION_TECHNIQUES : mapped
```

## 2. Tables

### Inventory
| Table | Key columns | Constraints / notes |
|---|---|---|
| `hosts` | id, hostname, os_release, kernel, docker_version, agent_version, last_heartbeat_at, status, buffer_overflow_count | `token_hash` (argon2) for the host agent token |
| `workloads` | id, host_id, identity_key, display_name, compose_project, compose_service | **UNIQUE(host_id, identity_key)**. identity_key = `compose:{project}/{service}`, or else `name:{name}\|repo:{image_repo}` |
| `images` | id, host_id, digest, repo_tags[], first_seen_at | **UNIQUE(host_id, digest)**. Digest = RepoDigest if present, else image ID |
| `container_instances` | id, host_id, workload_id, docker_id (64-hex), name, image_id, state, created_at_docker, first_seen_at, last_seen_at, removed_at, current_snapshot_evidence_id, is_disposable | **UNIQUE(host_id, docker_id)**. `is_disposable` comes from the label `containerguard.disposable=true` |

### Evidence & findings
| Table | Key columns | Constraints / notes |
|---|---|---|
| `evidence` | id, display_id (`EVD-n`), host_id, container_instance_id?, kind (`snapshot`,`docker_event`,`process_list`,`mounts`,`network`,`scan_summary`,`runtime_alert`,`tool_result`), source (`hostagent`,`trivy`,`falco`,`system`), payload jsonb (redacted), payload_sha256, observed_at, received_at | **Immutable**: no UPDATE grant for the app role. UNIQUE(source, payload_sha256, host_id) for dedup |
| `findings` | id, container_instance_id, workload_id, rule_id, severity, status (`open`,`advisory`,`resolved`,`suppressed`), observed jsonb, expected jsonb, evidence_id, recommendation, first_seen_at, last_seen_at, resolved_at | **Partial UNIQUE(container_instance_id, rule_id) WHERE status IN ('open','advisory')** |
| `runtime_events` | id, host_id, container_instance_id?, rule, priority, output, fields jsonb, dedup_key, evidence_id, observed_at | UNIQUE(dedup_key) (P3) |

### Scanning
| Table | Key columns | Notes |
|---|---|---|
| `image_scans` | id, image_id, status, trivy_version, db_updated_at, started_at, finished_at, error, summary jsonb (counts by severity), raw_report_path | The raw JSON is stored compressed on disk (or in a bytea table) for integrity checks |
| `vulnerabilities` | id, scan_id, vuln_id (CVE/GHSA), pkg_name, pkg_type, installed_version, fixed_version?, severity, title, primary_url | UNIQUE(scan_id, vuln_id, pkg_name, installed_version) |

### Cases & agents
| Table | Key columns | Notes |
|---|---|---|
| `incidents` | id, display_id (`INC-n`), host_id, workload_id, container_instance_id, category, severity, status, title, correlation_key, opened_at, updated_at, closed_at | Partial UNIQUE(correlation_key) WHERE status NOT IN ('resolved','dismissed') to prevent duplicates |
| `incident_evidence`, `incident_findings` | incident_id, evidence_id / finding_id, added_at, added_by (`system`/`agent`/`user`) | Composite PK |
| `investigations` | id, incident_id, status (`queued`,`running`,`awaiting_approval`,`completed`,`partial`,`failed`), llm_mode (`live`,`replay`,`record`), provider, model, thread_id, steps_used, tool_calls_used, tokens_in, tokens_out, started_at, finished_at, report jsonb | `thread_id` is the LangGraph checkpoint key |
| `agent_steps` | id, investigation_id, seq, node, input_digest, output jsonb, tool_name?, tool_args jsonb?, evidence_ids uuid[], tokens, latency_ms, error? | UNIQUE(investigation_id, seq) |
| `evidence_requests` | id, investigation_id, host_id, container_instance_id, kind (enum), params jsonb, status (`pending`,`leased`,`done`,`failed`,`expired`), leased_until, evidence_id?, error? | Leased by the host agent; expires after 60 s |
| `attack_techniques` | technique_id (PK, e.g. `T1611`), name, tactics[], description, url, platforms[] | Containers-matrix subset loaded from STIX |
| `investigation_techniques` | investigation_id, technique_id, confidence, rationale, evidence_ids[] | |
| LangGraph checkpoint tables | managed by `langgraph-checkpoint-postgres` | Created via its `setup()` inside the migration |

### Governance
| Table | Key columns | Notes |
|---|---|---|
| `users` | id, username, password_hash, created_at, last_login_at | MVP: one admin |
| `response_proposals` | id, investigation_id, action (`pause_container`,`unpause_container`,`recommend_config_change`), target_container_instance_id, params jsonb, rationale, evidence_ids[], impact, dry_run jsonb, policy_result (`allowed`,`advisory_only`,`denied`), policy_reasons[], status | |
| `approvals` | id, proposal_id (UNIQUE), decision (`approved`,`rejected`), decided_by, decided_at, payload_sha256, nonce (UNIQUE), expires_at, leased_at?, consumed_at? | Token = HMAC(key, canonical fields); the token itself is **not** stored, only the nonce and hash |
| `action_executions` | id, approval_id (UNIQUE), status (`succeeded`,`failed`,`rejected_by_executor`), pre_state jsonb, post_state jsonb, verified bool, error?, executed_at | |
| `audit_logs` | id (bigserial), at, actor_type (`user`,`hostagent`,`system`,`agent`), actor_id, action, target_type, target_id, details jsonb, prev_hash, hash | **INSERT-only** for the app role; hash chain |
| `jobs` | id, kind (`scan`,`investigate`,`resume_investigation`,`maintenance`), payload jsonb, status, attempts, max_attempts, run_after, locked_by, locked_until, last_error | Index on (status, run_after) — see ADR-002 |

## 3. Identity rules
- **Container instance** = (host_id, docker_id). This is never reused.
- **Workload** = a stable key derived as follows:
  1. compose labels `com.docker.compose.project` + `com.docker.compose.service`, else
  2. an explicit label `containerguard.workload`, else
  3. `name + image repository` (a weak key, flagged `identity_confidence=low`).
- Findings, incidents and the timeline are queryable by workload, so a recreated container keeps its history.

## 4. Deduplication keys
| Source | Key |
|---|---|
| Docker event | `sha256(host_id, docker_id, action, time_nano)` |
| Snapshot evidence | `sha256(canonical_json(normalized_snapshot))` → unchanged snapshots are not re-stored and only `last_seen_at` is bumped |
| Finding | open (instance, rule) |
| Incident | `correlation_key = host:{h}/workload:{w}/category:{c}` (+ time bucket in Phase 3) |
| Falco alert | `sha256(rule, docker_id, sorted output_fields)` + 60 s bucket |

## 5. Retention (demo defaults)
| Data | Retention |
|---|---|
| Docker events evidence | 30 days |
| Snapshots (non-current) | 30 days, but evidence linked to an incident is kept for the lifetime of the incident |
| Scans | Latest 5 per image + any linked to an incident |
| Audit logs | Never deleted by the app |

## 6. DB roles
| Role | Rights |
|---|---|
| `cg_migrator` | DDL (Alembic only) |
| `cg_app` | CRUD on app tables; **INSERT/SELECT only** on `audit_logs` and `evidence` |
| `cg_readonly` | SELECT (reporting / evaluation scripts) |
| `cg_maintenance` | DELETE on `evidence` / `runtime_events` / `image_scans` **only** for the retention job (§5); never on `audit_logs` |
