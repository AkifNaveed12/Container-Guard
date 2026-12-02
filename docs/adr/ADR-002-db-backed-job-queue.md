# ADR-002: PostgreSQL-backed job queue

- **Status:** Accepted (planning)
- **Date:** 2026-12-02

## Context
Trivy scans and LangGraph investigations must not block HTTP requests. The proposal leaves the queue open ("a database-backed task table … can be sufficient"). Load is tiny: one host, tens of jobs per hour.

## Decision
A `jobs` table, claimed with:
```sql
UPDATE jobs SET status='running', locked_by=:w, locked_until=now()+interval '5 min', attempts=attempts+1
WHERE id = (SELECT id FROM jobs WHERE status='queued' AND run_after<=now()
            ORDER BY run_after FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING *;
```
- One `worker` process with bounded concurrency: investigations ≤ 2, maintenance 1. Scans are executed by the host agent (ADR-004), so a scan job is just a lease handed out via `/work`.
- Expired leases are re-queued by a maintenance tick. `max_attempts` defaults to 3. Status changes go out through `NOTIFY`.
- Live UI updates use Postgres `LISTEN/NOTIFY` → SSE.

## Alternatives rejected
- Celery/RQ + Redis: more infrastructure, with no benefit at this scale.
- FastAPI `BackgroundTasks`: not durable across restarts (violates NFR-03).

## Consequences
One less service to run. Jobs survive restarts, and all queue state can be queried in SQL. The design is not built for high throughput, which is fine for the stated scope.
