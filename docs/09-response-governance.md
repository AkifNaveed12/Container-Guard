# 09 — Response Governance

## 1. Action catalogue (closed set)
| Action | Executable? | Phase | Preconditions |
|---|---|---|---|
| `recommend_config_change` | **No.** Advisory text plus a suggested compose diff | 2 | — |
| `pause_container` | Yes | 3 | Target `is_disposable`; state `running` |
| `unpause_container` | Yes | 3 | Target `is_disposable`; state `paused` |

Anything else the model produces fails Pydantic validation and is discarded (and logged). Recreating, stopping, removing, isolating the network or changing the firewall are **out of scope**.

## 2. Lifecycle
```mermaid
stateDiagram-v2
  [*] --> proposed: agent plan_response
  proposed --> denied: policy_check fails
  proposed --> advisory: non-executable action
  proposed --> pending_approval: policy allowed
  pending_approval --> rejected: admin rejects
  pending_approval --> expired: no decision in 24h
  pending_approval --> approved: admin approves (token minted, 10 min TTL)
  approved --> executed_verified: executor ok + post-state verified
  approved --> execution_failed: docker error / verify mismatch
  approved --> executor_refused: token/label/state check fails
  approved --> token_expired: not consumed within TTL
  denied --> [*]
  advisory --> [*]
  rejected --> [*]
  expired --> [*]
  executed_verified --> [*]
  execution_failed --> [*]
  executor_refused --> [*]
  token_expired --> [*]
```
Every transition is written to `audit_logs` and the incident timeline.

## 3. Deterministic policy check (`governance/policy.py`)
1. The action is in the catalogue and allowed for the current phase (feature flag `EXECUTOR_ENABLED`).
2. The target container instance exists, belongs to the incident's host, and is not removed.
3. For executable actions: `is_disposable == true` (label read from the **latest** snapshot).
4. The state precondition is met in the latest snapshot.
5. No other approved, unconsumed action exists for the same target.
6. `evidence_ids` is non-empty and every ID exists.

## 4. Approval token (ADR-005)
```
canonical = json.dumps({
  "approval_id": …, "proposal_id": …, "action": "pause_container",
  "host_id": …, "docker_id": "<64-hex>", "params": {},
  "nonce": "<128-bit random>", "expires_at": "2026-…Z"
}, sort_keys=True, separators=(",",":"))
payload_sha256 = sha256(canonical)
token = base64url(canonical) + "." + base64url(HMAC_SHA256(APPROVAL_KEY, canonical))
```
- Minted by `api` on approval. The DB stores `payload_sha256`, `nonce` and `expires_at`, **not the token**.
- The token is delivered to the host agent only inside a `/work` response, over the authenticated channel.
- `APPROVAL_KEY` exists only in the `api` env and `/etc/cg-hostagent/config.toml` (root 0600, readable by the cg-hostagent user).

## 5. Executor checks (in order; any failure → `executor_refused`, reported back)
1. HMAC verifies (constant-time compare).
2. `expires_at` > now (allowing ±30 s skew).
3. `host_id` == own host ID.
4. The action is in the executor's **local** allowlist (hard-coded: pause, unpause).
5. Fresh `inspect(docker_id)` succeeds, and the label `containerguard.disposable=true` is present **now**.
6. The state precondition holds now.
7. Perform the operation.
8. Re-inspect and verify the expected post-state → `verified=true/false`.
9. Report the result. The server consumes the nonce with `UPDATE approvals SET consumed_at=now() WHERE nonce=? AND consumed_at IS NULL`. If 0 rows are updated, the attempt is a replay: it is flagged and audited.

Note: delivery is also single-shot. An approved action is handed out by `/work` at most once (`leased_at` is set atomically with `UPDATE … WHERE leased_at IS NULL`), so two concurrent pollers can never both receive it. The nonce is consumed when the result is reported (step 9).

## 6. Dry run
`dry_run` is computed by the server from the latest snapshot: the exact SDK call, the current state, the expected post-state, and affected published ports and networks ("service on 0.0.0.0:8080 will stop responding"). It is shown in the approval UI before the confirm field.

## 7. Audit log
- `audit_logs` row: actor, action, target, details (no secrets), `prev_hash`, `hash = sha256(prev_hash || canonical(row))`.
- `cg-api audit verify` recomputes the hash chain and reports the first break.
- Audited actions: login/logout/failed login, settings change, scan requested, investigation started/finished, proposal created/denied, approval decided, token expired, action leased/executed/refused/failed, incident status change, exception file reload.

## 8. Security test matrix (feeds doc 10)
| Case | Expected |
|---|---|
| Execute without approval | Nothing is delivered to the executor; 0 Docker calls |
| Rejected proposal | Nothing is delivered |
| Expired token | `executor_refused: expired` |
| Payload tampered (docker_id changed) | HMAC fails → refused |
| Replay the same token | Second attempt refused + `replay_detected` audit |
| Target lost the disposable label after approval | Refused at step 5 |
| Target recreated (new docker_id, same name) | Refused at step 5 (not found) |
| Target already paused | Refused at step 6 |
| Worker attempts to mint a token | Impossible: no key (config test) |
| Admin double-clicks approve | One approval (UNIQUE proposal_id); 409 on the second |
