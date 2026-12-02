# ADR-006: LLM provider abstraction with record/replay

- **Status:** Accepted (planning)
- **Date:** 2026-12-02

## Context
Gemini and Groq free tiers have quotas that can change, and network outages happen. LLM output is non-deterministic, which breaks CI tests and live demos. The proposal requires an offline demonstration (§9.1, §15.3).

## Decision
- `agents/llm/provider.py` exposes `chat_model(role)` and selects by setting: `live:gemini` (primary), `live:groq` (fallback on 429/5xx), `replay`, `record`, and optionally `ollama`.
- **Record:** a wrapper stores `{prompt_hash, request, response, model, usage}` under `tests/fixtures/llm/<scenario>/`.
- **Replay:** responses are served by `prompt_hash`, computed over normalized messages with volatile fields (IDs, timestamps) replaced by stable placeholders. A miss raises an error in tests; in demo mode it falls back to the deterministic baseline report and is labelled as such.
- Temperature is 0, structured output is used everywhere, and the provider, model and prompt version are stored with every step.
- A token budget applies per run, plus a global daily cap.
- Model IDs are configuration, not code. Before recording fixtures, check the providers' current model list and free-tier limits.

## Consequences
CI never calls an external API. The viva demo works offline. The cost is that recordings must be refreshed when prompts change (`make record SCENARIO=…`).
