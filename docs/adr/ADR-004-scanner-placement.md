# ADR-004: Trivy runs inside the host agent with a pinned DB

- **Status:** Accepted (planning)
- **Date:** 2026-12-02

## Context
`trivy image <ref>` scans local images through the Docker daemon, so it needs socket access (or a `docker save` tarball, which also needs the daemon). Per ADR-003, only the host agent has the socket. Demos must be reproducible, but the Trivy vulnerability DB changes daily.

## Decision
- The host agent's `scanner` module runs
  `["trivy","image","--format","json","--quiet","--scanners","vuln","--cache-dir",CACHE,"--skip-db-update","--timeout","300s", <image-ref>]`
  as an argument list (never through a shell). The target must be an image ID or digest present in the host inventory.
- One scan runs at a time. The report is gzipped and posted to `/internal/v1/hostagent/scans/{id}/result`. The API parses it and stores rows.
- The DB is updated only by an explicit `cg-hostagent trivy-update` command (or a daily timer, switched off during demos). `trivy --version` and the DB `UpdatedAt` are recorded with every scan.
- Scans are reused by digest within the TTL (24 h).

## Consequences
Scans are deterministic for a fixed DB, and the backend needs no daemon access. The trade-off is that the scanner shares the privileged process, which is mitigated by the fixed args, the inventory-validated target and the timeout.
