# ADR-001: Single monorepo

- **Status:** Accepted (planning)
- **Date:** 2026-12-02

## Context
There are three deployables (web, api/worker, hostagent) built by two developers. Shared contracts (API schemas, fixtures, policies) change often in the early weeks.

## Decision
Use one Git repository with `apps/web`, `services/api`, `services/hostagent`, `packages/contracts`, `policies`, `deploy`, `tests/fixtures`, `docs`. Each has its own lockfile (`uv.lock`, `pnpm-lock.yaml`). The TS client is generated from FastAPI's OpenAPI into `packages/contracts`.

## Consequences
- A contract change and the code that consumes it land in one PR, so drift between halves is caught in review.
- A single CI workflow with path filters.
- The repo grows larger, which is acceptable at this scale.
