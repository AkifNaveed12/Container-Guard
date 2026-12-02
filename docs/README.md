# ContainerGuard — Development Documentation

These are the engineering docs for ContainerGuard. They turn the proposal (`ContainerGuard_Operating_Systems_Project_Proposal.docx`) into requirements, design and a roadmap we can build from.

> **Status:** Planning phase (branch `planning`). Coding does not start until both team members have reviewed and merged these docs.

## Reading order
| # | Document | Purpose |
|---|---|---|
| 01 | [Problem & Vision](01-problem-and-vision.md) | What we solve, for whom, what we won't claim |
| 02 | [Requirements (SRS)](02-requirements-srs.md) | FR/NFR IDs, user stories, acceptance criteria, traceability |
| 03 | [Architecture](03-architecture.md) | Components, trust boundaries, deployment, sequence flows |
| 04 | [Threat Model](04-threat-model.md) | STRIDE analysis of ContainerGuard itself |
| 05 | [Data Model](05-data-model.md) | PostgreSQL schema, identity, dedup, retention |
| 06 | [API Specification](06-api-spec.md) | Public, internal and SSE contracts; error model |
| 07 | [Policy Rules](07-policy-rules.md) | The 12 configuration rules, precisely specified |
| 08 | [Agent Design](08-agent-design.md) | LangGraph state, nodes, tools, budgets, replay |
| 09 | [Response Governance](09-response-governance.md) | Proposals, approval tokens, executor, audit |
| 10 | [Test & Evaluation](10-test-and-evaluation.md) | Test pyramid, demo scenarios, metrics |
| 11 | [Roadmap](11-roadmap.md) | Weekly plan, phase gates, owners, risks |
| 12 | [Dev Environment](12-dev-environment.md) | Ubuntu VM, tooling, repo layout, Git workflow |

## Architecture Decision Records
| ADR | Decision |
|---|---|
| [ADR-001](adr/ADR-001-monorepo.md) | Single monorepo |
| [ADR-002](adr/ADR-002-db-backed-job-queue.md) | PostgreSQL-backed job queue, no Redis/Celery |
| [ADR-003](adr/ADR-003-hostagent-sole-docker-access.md) | Host agent is the only Docker socket holder; evidence requests are pulled |
| [ADR-004](adr/ADR-004-scanner-placement.md) | Trivy runs in the host agent with a pinned DB |
| [ADR-005](adr/ADR-005-pull-executor-signed-approvals.md) | Pull-based executor with HMAC-bound approvals |
| [ADR-006](adr/ADR-006-llm-abstraction-record-replay.md) | LLM provider abstraction plus record/replay |
| [ADR-007](adr/ADR-007-falco-driver.md) | Falco modern eBPF driver; spike in Week 1 |

## Glossary
| Term | Meaning |
|---|---|
| **Host agent** (`cg-hostagent`) | The privileged systemd service on Ubuntu. It is the only component that talks to Docker Engine. It contains the collector, evidence handler, Trivy runner and executor. |
| **Workload** | A stable logical identity (compose project + service, or name + image repository) that outlives individual container instances. |
| **Container instance** | One Docker container ID. A new one is created each time a container is recreated. |
| **Finding** | A deterministic output of a configuration rule or a scanner. |
| **Evidence** | An immutable, ID-tagged record of an observed fact (snapshot, scan row, runtime alert, tool result). |
| **Incident** | A case that groups related findings and evidence for investigation. |
| **Investigation** | One LangGraph run over an incident. |
| **Proposal** | A typed, machine-checkable response action suggested by the agent. Nothing executes without approval. |
| **Approval token** | A one-time HMAC credential bound to an exact proposal payload, target and expiry. |
| **Disposable container** | A container labelled `containerguard.disposable=true`. It is the only kind the executor may act on. |
