# 01 — Problem & Vision

## 1. The problem
Docker containers share the host kernel and are isolated only by Linux primitives: namespaces, cgroups, capabilities, seccomp, mount and user mappings. A container can work perfectly as an application and still be a host-compromise risk. Examples are `--privileged`, a mounted `/var/run/docker.sock`, `--pid=host`, or a writable bind of `/etc`.

The signals needed to judge that risk are spread across several places:

| Signal | Where it lives today | Problem |
|---|---|---|
| Configuration | `docker inspect`, daemon events | Hundreds of fields, nothing to compare them against |
| Known vulnerabilities | Trivy JSON | Long and repetitive; no link to the running workload |
| Runtime behaviour | Falco alerts | Each alert needs manual follow-up queries |
| Decisions and actions | Shell history, memory | Not auditable |

Small teams and students lack the time and expertise to link these signals, rank them, and decide on a **safe** action. The obvious shortcut is to "let an AI agent run Docker commands". That is dangerous: Docker API access is effectively root on the host.

### Formal problem statement
> Design and evaluate an Ubuntu-based platform that continuously discovers Docker workloads, detects selected configuration and runtime risks, scans images for known vulnerabilities, runs evidence-grounded investigations using LangGraph, and provides a secure, administrator-controlled response workflow.

## 2. Vision
**One local-first workspace where security *facts* come from deterministic sensors, *interpretation* comes from a constrained AI investigator, and *authority* stays with a human.**

```mermaid
flowchart LR
  subgraph Facts["Deterministic layer — facts"]
    D[Docker inventory + events] --> R[12 config rules]
    T[Trivy image scans]
    F[Falco runtime alerts]
  end
  subgraph Interp["Agentic layer — interpretation"]
    G[LangGraph investigation<br/>read-only typed tools]
  end
  subgraph Auth["Governance layer — authority"]
    A[Admin approval] --> X[Allowlisted executor] --> AU[(Append-only audit)]
  end
  R --> I[Incident]
  T --> I
  F --> I
  I --> G --> P[Typed proposal] --> A
```

### Design principles
1. **Sensors decide facts; the AI never invents them.** Every claim in an agent report cites an evidence ID, or is labelled a hypothesis.
2. **Least privilege by construction.** Only the host agent touches the Docker socket. The API, worker, LLM and UI never do (ADR-003).
3. **The AI proposes, a human approves, the executor verifies.** Approval is bound to the exact payload, is single-use and expires (ADR-005).
4. **Untrusted content stays untrusted.** Container logs, labels, image metadata and retrieved documents are data, never instructions.
5. **Reproducible demos.** Pinned scanner DB, recorded LLM responses and replayable runtime events (ADR-004, ADR-006).
6. **Useful without AI.** Phase 1 is a complete product on its own.

## 3. Stakeholders
| Stakeholder | Need | How ContainerGuard serves it |
|---|---|---|
| Developers / DevOps | Understandable security feedback | Findings with evidence and remediation text |
| System administrators | Visibility and control | Inventory, incidents, approval queue, audit |
| Security learners / analysts | Context and repeatable investigations | ATT&CK-linked, evidence-cited reports |
| Academic evaluators | Measurable OS-level behaviour | Fixture-based precision/recall, latency, authorization tests |

## 4. Objectives (measurable)
| ID | Objective | Success metric |
|---|---|---|
| O1 | Reliable Docker inventory with reconciliation | Inventory converges within 1 reconcile interval after collector restart; 0 lost containers in the restart test |
| O2 | 12 transparent configuration rules | 100% pass on the labelled fixture set (precision and recall reported per rule) |
| O3 | Trivy integration with digest deduplication | 0 omitted CVE rows versus raw JSON on reference scans |
| O4 | Stateful, bounded LangGraph investigation | 100% of factual claims carry evidence IDs or a hypothesis label |
| O5 | Governed response | 0 unauthorized executions across the authorization test suite |
| O6 | Professional dashboard + API | All 8 screens usable end-to-end on one Ubuntu VM |
| O7 (stretch) | Falco runtime intake + correlation | Selected demo alert reaches an incident (live or via replay) |

## 5. Non-goals (explicitly out of scope)
- Comprehensive malware detection, or proof that a CVE is actually exploitable
- Container-escape *prevention*: we detect risky configuration; we do not enforce
- Autonomous production incident response
- Production container recreation, network isolation, host firewall changes
- Multi-host control (only the identity abstraction is designed)
- Kubernetes, Podman, rootless Docker, Windows containers
- Guaranteed uptime on public or free cloud hosting

## 6. Phase overview
| Phase | Status | Outcome |
|---|---|---|
| 1 — Essential security platform | **Mandatory (MVP)** | Inventory, 12 rules, Trivy, full-stack dashboard, persistence |
| 2 — Agentic investigation + governed response | **Mandatory (MVP)** | LangGraph triage/investigation/knowledge/planning, reports, approvals |
| 3 — Runtime security + validation | Stretch | Falco, correlation, pause/unpause executor, benchmark |

Details: [02-requirements-srs.md](02-requirements-srs.md) and [11-roadmap.md](11-roadmap.md).
