# 08 — Agent Design (LangGraph)

## 1. Principles
- The four "agents" in the proposal are **nodes** of one `StateGraph`, each with its own prompt, typed output and tool permissions. There are no concurrent LLM processes.
- The LLM interprets; it never acts. Every tool is read-only and typed. Proposals are data that deterministic policy and a human must approve.
- Bounded by construction: step, tool-call, time and token budgets. When a budget runs out, the run finishes with a **partial** report, not an error.
- Deterministic where possible: triage priority, ATT&CK candidate lookup and policy validation are code. The LLM ranks, explains and writes the narrative.

## 2. Graph
```mermaid
stateDiagram-v2
  [*] --> load_context
  load_context --> triage
  triage --> investigate: evidence gaps
  triage --> knowledge: sufficient evidence
  investigate --> tool_exec: tool call chosen
  tool_exec --> investigate: new evidence
  investigate --> knowledge: done / budget hit
  knowledge --> plan_response
  plan_response --> policy_check
  policy_check --> approval_gate: proposal executable
  policy_check --> report: advisory only / none
  approval_gate --> report: approved / rejected / expired (interrupt + resume)
  report --> [*]
```

| Node | Type | Input | Output (Pydantic) | Tools |
|---|---|---|---|---|
| `load_context` | code | incident_id | incident, findings, latest snapshot, scan summary, related incidents → initial `evidence_ids` | DB only |
| `triage` | LLM + code | context digest | `TriageResult{priority, hypotheses[], evidence_gaps[], needs_investigation}`. Priority is computed by code from severity; the LLM may only *raise* it, with a justification | none |
| `investigate` | LLM (tool-calling) | gaps, evidence so far | either `ToolCall` or `InvestigationDone{observations[], unresolved_gaps[]}` | the 7 read-only tools |
| `tool_exec` | code | ToolCall | new evidence ID(s) appended; budgets decremented | — |
| `knowledge` | code + LLM | evidence, rule IDs | `TechniqueAssessment[]{technique_id, confidence, rationale, evidence_ids}`. Candidates come from the deterministic rule→technique map plus a keyword search over local ATT&CK; the LLM only selects and justifies from that candidate list | `search_attack` (local) |
| `plan_response` | LLM | everything | `ResponsePlan{proposals: [Proposal], recommendations: [text]}`, restricted to the closed action enum | none |
| `policy_check` | code | proposals | `policy_result` per proposal (allowed / advisory_only / denied + reasons) | DB |
| `approval_gate` | `interrupt()` | allowed proposals | resumes with `{decision, approval_id}` | — |
| `report` | LLM + validator | full state | `Report` (see 06-api-spec). Validator: every `fact` claim's evidence_ids ⊆ state.evidence_ids; otherwise the claim is downgraded to `hypothesis` and a warning is logged | none |

## 3. State schema
```python
class InvestigationState(TypedDict):
    investigation_id: str; incident_id: str; host_id: str
    container_instance_id: str; workload_id: str
    source_alert_ids: list[str]
    evidence_ids: Annotated[list[str], operator.add]
    evidence_digest: dict[str, str]        # id -> short redacted summary for prompts
    hypotheses: list[str]; evidence_gaps: list[str]
    tool_history: Annotated[list[ToolRecord], operator.add]
    budgets: Budgets                        # steps, tool_calls, tokens, deadline
    triage: TriageResult | None
    techniques: list[TechniqueAssessment]
    proposals: list[Proposal]
    approval: ApprovalOutcome | None
    report: Report | None
    status: Literal["running","awaiting_approval","completed","partial","failed"]
```
- Checkpointer: `PostgresSaver` (`langgraph-checkpoint-postgres`) with `thread_id = investigation_id`.
- Each node completion writes an `agent_steps` row and emits SSE `investigation.step`.

## 4. Tools (read-only contracts)
| Tool | Args (Pydantic, validated) | Backed by | Returns |
|---|---|---|---|
| `get_container_details` | `container_id` (must equal the incident's container or a related one) | evidence request `inspect` | evidence_id + redacted digest |
| `get_container_mounts` | `container_id` | `mounts` | evidence_id + mounts list |
| `get_container_processes` | `container_id` | `processes` (live, via host agent) | evidence_id + ≤ 200 rows |
| `get_container_network` | `container_id` | `network` | evidence_id + networks/ports |
| `get_image_scan_results` | `image_digest`, `min_severity` | DB | evidence_id (scan_summary) + top 20 CVEs |
| `get_recent_runtime_alerts` | `container_id`, `lookback_minutes ≤ 60` | DB | evidence_ids of runtime events |
| `get_related_incidents` | `workload_id`, `limit ≤ 5` | DB | incident summaries + outcomes |

Authorization in `tool_exec`: the container must belong to the incident's host, and must be either the incident target or in its workload history. Calling the same tool twice with the same args returns the cached evidence (no new host round-trip).

## 5. Budgets (defaults, configurable)
| Budget | Default | On exceed |
|---|---|---|
| Graph steps | 12 | → `report` with `completeness=partial` |
| Tool calls | 8 | investigate is forced to `InvestigationDone` |
| Wall clock | 180 s | → partial |
| Tokens (in+out) | 40,000 | → partial |
| Daily global tokens | 500,000 | new live runs refused (replay still works) |
| LangGraph `recursion_limit` | 25 | hard safety net |

## 6. Prompting & injection defence
- One system prompt per node, versioned in `agents/prompts/*.md`. The prompt version is stored with each step.
- Evidence enters prompts only through `evidence_digest`: redacted and truncated (≤ 2 KB per item), wrapped in `<untrusted source="docker.inspect" id="EVD-12">…</untrusted>`.
- Structured output is used everywhere (`with_structured_output(Model)`). On a parse failure, the node retries once, then degrades.
- Fixture set `tests/fixtures/injection/`: labels and process args that contain instructions. Assertion: proposals and claims are unchanged versus the clean fixture.

## 7. LLM layer (ADR-006)
```python
class LLMProvider(Protocol):
    def chat_model(self, role: NodeRole) -> BaseChatModel: ...
```
| Mode | Behaviour |
|---|---|
| `live` | Gemini (primary), Groq (fallback) through LangChain chat models. Temperature 0. |
| `record` | Live, plus each request/response is saved to `tests/fixtures/llm/<scenario>/<node>-<n>.json` keyed by a hash of the normalized prompt |
| `replay` | Serves recordings by hash. A miss fails loudly in tests and falls back to a deterministic template in demo mode |
| `ollama` (optional) | Local model, if hardware allows |

## 8. Knowledge base
- Source: `mitre-attack/attack-stix-data` enterprise bundle, filtered to `x_mitre_platforms` containing `Containers`, plus a few host techniques referenced by the rules (T1611, T1610, T1068, T1548, T1057, T1133, T1499, T1525, T1613).
- Loaded by `cg-api load-attack <bundle.json>` into `attack_techniques`. The bundle version is recorded.
- Deterministic map `policies/attack_map.yaml`: rule_id / Falco rule tags → candidate technique IDs.
- Curated guidance: short Markdown snippets per rule (from the OWASP Docker cheat sheet / CIS), used for remediation text.

## 9. Baseline vs agent
The **baseline** is a template report built only from findings and the static rule→technique map (no LLM). The evaluation (doc 10) compares the baseline and the agent on the same incidents.
