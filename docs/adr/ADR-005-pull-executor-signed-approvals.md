# ADR-005: Pull-based executor with HMAC-bound, single-use approvals

- **Status:** Accepted (planning)
- **Date:** 2026-12-02

## Context
The proposal requires a one-time approval bound to the payload, host and container, with the executor re-checking it (§15.2). It does not specify the mechanism or where the executor runs.

## Decision
- The executor is a module of `cg-hostagent`. It receives approved actions only via the `/work` long-poll (ADR-003).
- On approval, `api` mints `token = b64(canonical) + "." + b64(HMAC-SHA256(APPROVAL_KEY, canonical))`. The canonical JSON binds approval_id, proposal_id, action, host_id, the **immutable docker_id**, params, a 128-bit nonce and expires_at (10 min).
- `APPROVAL_KEY` exists only in `api` and `cg-hostagent`. The `worker` (where the LLM code runs) never has it.
- The executor verifies the HMAC, expiry, host, its **local** action allowlist (pause/unpause), the current `containerguard.disposable=true` label and the state precondition. It then acts, re-inspects to verify, and reports. The server consumes the nonce atomically, so a replay is detected.
- Full check order and test matrix: [doc 09](../09-response-governance.md).

## Alternatives rejected
- Asymmetric signatures (Ed25519): stronger key separation, but not needed while api and the host agent are on the same host. Revisit for multi-host.
- Executor as a separate HTTP service: inbound attack surface.

## Consequences
A compromised worker or LLM cannot cause execution. A compromised `api` could mint tokens, but the executor's local allowlist (disposable label, pause/unpause only) still bounds the damage.
