# agent-replay

**Deterministic Flight Recorder & Time-Travel Debugger for AI Agents.**

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](pyproject.toml)

`agent-replay` records every LLM prompt/response, tool call input/output, latency, and token count into a portable, human-inspectable `.cassette.sqlite` file—enabling **offline time-travel replay in `<1 ms`**, deterministic step-by-step assertion diffing, and zero-cost CI regression gates.

## 60-Second Quickstart

```bash
pip install agent-replay
agent-replay demo
```

## Python SDK

```python
from agent_replay import replay

@replay.record("checkout_flow", cassette="cassettes/checkout.cassette.sqlite")
def run_checkout():
    plan = replay.step("llm", "gpt-4o-mini", {"prompt": "Plan"}, lambda: {"ok": True})
    inv = replay.step("tool", "check_inventory", {"sku": "SKU-42"}, lambda: {"qty": 5})
    return plan, inv

# Zero-cost offline CI replay (raises ReplayMismatchError on drift):
with replay.playback("checkout_flow", cassette="cassettes/checkout.cassette.sqlite", strict=True):
    run_checkout()
```

Or wrap any OpenAI-compatible client:

```python
client = replay.wrap_client(openai_client)
```

## CLI Commands

- `agent-replay demo [--json]` — Record 4-step trajectory, inject a step #3 failure, and replay offline with color-coded diff table.
- `agent-replay inspect <cassette.sqlite> [--flow NAME] [--json]` — Inspect recorded steps, latencies, and token totals.
- `agent-replay diff <base.cassette.sqlite> <cand.cassette.sqlite> [--strict] [--json]` — Deterministic CI regression diff (exits `1` on drift with `--strict`).

## Benchmarks

Measured locally with `python benchmarks/bench_replay.py` (50 iterations per trajectory size, Python 3.12 on Apple Silicon):

| Trajectory Size | Offline Replay Median (ms) | Offline Replay P95 (ms) | Diff Median (ms) |
| ---: | ---: | ---: | ---: |
| 4 steps | 0.164 | 0.189 | 0.310 |
| 20 steps | 0.227 | 0.255 | 0.411 |
| 50 steps | 0.361 | 0.375 | 0.620 |

## Governance & Security

- [Security Policy & Zero-Egress Guarantee](SECURITY.md)
- [Architecture & Sequence Diagram](ARCHITECTURE.md)
- [Launch Blog Draft](docs/LAUNCH_BLOG_DRAFT.md)
- [Apache License 2.0](LICENSE)
