# ADR-003: Host agent is the sole Docker client; evidence requests are pulled

- **Status:** Accepted (planning)
- **Date:** 2026-12-02

## Context
The proposal separates a privileged collector from the unprivileged backend and AI layer (§15.1). It also gives the agent tools that need **live** host data (`get_container_processes` needs `docker top`, plus mounts and network) (§11.1), but never says how the unprivileged side obtains them. Mounting the Docker socket into `api`/`worker` would void the separation: a read-only mount of the socket does not make the API read-only.

## Decision
1. `cg-hostagent` (systemd) is the **only** process with Docker socket access.
2. It is **outbound-only**: no listening port. It pushes telemetry to `/internal/v1/hostagent/*` and long-polls `GET /internal/v1/hostagent/work?wait=25` for leased work items: evidence requests, scan jobs, approved actions.
3. An evidence request carries a closed-enum `kind` (`inspect`, `mounts`, `processes`, `network`, `stats`, `recent_events`) plus validated params. The agent maps each kind to a fixed SDK call with bounded output, then redacts and posts back the result. The API stores it as immutable `evidence`.
4. Worker tools insert a request and wait for it (≤ 20 s). If the host agent is offline, the tool returns `unavailable` and the graph records an evidence gap.

## Alternatives rejected
- Socket in the API/worker: breaks privilege separation (threats E1, E3).
- Host agent exposing an HTTP API: adds an inbound attack surface on the privileged process.
- Only cached snapshots, no live queries: process lists would be unavailable or stale.

## Consequences
- Wake-up latency is low, because the long-poll returns as soon as work exists (triggered by Postgres NOTIFY).
- The privileged code surface stays small and auditable.
- The same channel serves scans (ADR-004) and actions (ADR-005).
