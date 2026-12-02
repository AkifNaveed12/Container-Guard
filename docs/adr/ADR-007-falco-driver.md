# ADR-007: Falco driver choice and early compatibility spike

- **Status:** Proposed. Decided after the Week-1 spike
- **Date:** 2026-12-02

## Context
The proposal schedules Falco for Week 10 and lists driver/kernel compatibility as a risk. Discovering an incompatibility that late would leave no time to adapt.

## Decision (proposed)
- Target Ubuntu 24.04 (kernel 6.8+) with Falco's **`modern_ebpf`** driver (CO-RE; needs no kernel headers or module build).
- **Week-1 spike** (timeboxed to 4 h):
  1. Install the pinned Falco version and configure the `modern_ebpf` driver.
  2. Run `docker exec -it <test> sh` and confirm that the "Terminal shell in container" alert fires with `container.id`.
  3. Read a sensitive file (e.g. `/etc/shadow`) inside a test container and confirm the corresponding rule fires.
  4. Save both alert JSONs as replay fixtures under `tests/fixtures/falco/`.
- Forwarding: Falcosidekick webhook output → `POST /internal/v1/runtime/alerts` with a bearer token header.
- **Outcome recorded here:** `GO (modern_ebpf)`, `GO (legacy ebpf/kmod)` or `NO-GO → replay-only` (FR-RT-03). In every case, the ingestion contract is built and tested against the fixtures.

## Spike result
_To be filled in Week 1._

## Consequences
The Phase-3 risk is resolved in Week 1 instead of Week 10. Replay fixtures exist regardless, so the runtime pipeline can be demoed even if the driver fails.
