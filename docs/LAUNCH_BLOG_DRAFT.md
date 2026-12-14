# Stop Burning API Credits to Reproduce Step #6: Deterministic Time-Travel Debugging for AI Agents

## The Real Production Bottleneck

Every AI engineer and SDET debugging a multi-step LangGraph, MCP, or Playwright agent knows the pain: step #6 fails intermittently, and to reproduce or test a fix, you have to re-run steps #1–#5 against live LLMs—waiting 20–40 seconds and burning tokens only for step #2 to take a slightly different branch.

## Why Existing Approaches Fail

1. **HTTP VCR proxies alone:** Generic HTTP record/replay tools don't understand agent step boundaries (`llm` vs `tool`), token counts, or semantic input/output hashing.
2. **Manual JSON mocks:** Hand-maintained fixture dicts rot the moment a prompt template or tool schema changes.
3. **Cloud observability dashboards:** Tracing UIs show you *why* yesterday's run failed, but they don't give your local `pytest` suite a deterministic, offline replay engine.

## The Deterministic Architecture: `agent-replay`

`agent-replay` is an Apache-2.0 Python SDK and CLI built on a single portable `.cassette.sqlite` file:

1. **Record Once (`@replay.record`):** Captures every `llm` and `tool` step with canonical JSON, SHA-256 `input_hash`/`output_hash`, latency, and token counts.
2. **Offline Time-Travel Playback (`with replay.playback(..., strict=True)`):** Replays the entire trajectory offline in milliseconds—raising `ReplayMismatchError` immediately if prompt inputs or step order drift.
3. **Deterministic CI Diffing (`agent-replay diff --strict`):** Compares baseline and candidate cassettes step-by-step (`MATCH`, `INPUT_DRIFT`, `OUTPUT_DRIFT`, `STATUS_CHANGE`, `MISSING`, `ADDED`).

## 60-Second Copy-Paste Quickstart

```bash
pip install agent-replay
agent-replay demo
```

The demo records a 4-step checkout trajectory, injects a `PaymentGatewayTimeout` fault at step #3, replays it offline in sub-millisecond time, and prints a color-coded step diff table isolating the exact failure.
