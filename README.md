# agent-replay

**Deterministic flight recorder and time-travel debugger for AI agents.**

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](pyproject.toml)

---

## The Problem

Debugging a multi-step AI agent in CI shouldn't feel like playing a slot machine with your OpenAI bill.

Every time you run an integration test against live LLMs and tools:
1. **Non-determinism hides real regressions.** Did your prompt change break step #3, or did the model just wake up in a creative mood?
2. **Slow, expensive feedback loops.** Waiting 12 seconds and burning tokens just to reproduce a payment-tool failure at step #4 kills iteration speed.
3. **Flaky CI pipelines.** One upstream rate limit or 504 turns a green PR red—so teams start ignoring test failures altogether.

## The Solution

`agent-replay` records every LLM prompt/response, tool call input/output, latency, and token count into a single, portable, human-inspectable `.cassette.sqlite` file.

Once recorded, you get **offline time-travel replay in `<1 ms`**, strict SHA-256 input/output drift detection, and **\$0 CI regression gates**—no mocks to hand-maintain, no network calls required.

---

## Real Measured Benchmarks

Measured locally with `python benchmarks/bench_replay.py` (50 iterations per trajectory size, Python 3.12 on Apple Silicon):

| Trajectory Size | Offline Replay Median (ms) | Offline Replay P95 (ms) | Diff Median (ms) |
| ---: | ---: | ---: | ---: |
| 4 steps | 0.164 | 0.189 | 0.310 |
| 20 steps | 0.227 | 0.255 | 0.411 |
| 50 steps | 0.361 | 0.375 | 0.620 |

Even a 50-step agent trajectory replays offline in **0.36 ms**—fast enough to run hundreds of agent regression tests on every commit.

---

## 60-Second Quickstart

Install the CLI and run the built-in self-contained demo (records a 4-step checkout trajectory, injects a step #3 payment gateway timeout, replays offline, and prints the color-coded diff table):

```bash
pip install agent-replay
agent-replay demo
```

Or clone and run from source:

```bash
git clone https://github.com/yoursamitgupta/agent-replay.git
cd agent-replay
pip install -e ".[dev]"
agent-replay demo
```

---

## Python SDK

Record a live trajectory once, then replay it offline forever in pytest or CI:

```python
from agent_replay import replay

@replay.record("checkout_flow", cassette="cassettes/checkout.cassette.sqlite")
def run_checkout():
    plan = replay.step("llm", "gpt-4o-mini", {"prompt": "Plan"}, lambda: {"ok": True})
    inv = replay.step("tool", "check_inventory", {"sku": "SKU-42"}, lambda: {"qty": 5})
    return plan, inv

# Zero-cost offline CI replay (raises ReplayMismatchError on input or step-order drift):
with replay.playback("checkout_flow", cassette="cassettes/checkout.cassette.sqlite", strict=True):
    run_checkout()
```

Or wrap any OpenAI-compatible client directly:

```python
client = replay.wrap_client(openai_client)
```

---

## CLI Commands

| Command | Description |
| :--- | :--- |
| `agent-replay demo [--json]` | Record a 4-step trajectory, inject a step #3 failure, and replay offline with a diff table. |
| `agent-replay inspect <cassette.sqlite> [--flow NAME] [--json]` | Inspect recorded steps, latencies, token totals, and input hashes. |
| `agent-replay diff <base.cassette.sqlite> <cand.cassette.sqlite> [--flow NAME] [--strict] [--json]` | Deterministic CI regression diff between two cassettes (exits `1` on drift with `--strict`). |
| `agent-replay --version` | Print installed version. |

---

## How It Works

```text
Live Run (@replay.record) ──▶ Canonical JSON + SHA-256 Hashes ──▶ .cassette.sqlite
                                                                        │
CI / Local Debug (replay.playback) ◀── Strict Hash & Order Check ◀──────┘
                                       (<1 ms, $0 API cost, zero egress)
```

- **Portable SQLite cassettes:** Plain `.cassette.sqlite` files you can commit alongside tests, query with `sqlite3`, or inspect from the CLI.
- **Deterministic boundaries:** Canonical sorted JSON + SHA-256 `input_hash` / `output_hash` ensure silent drift never slips past CI.
- **Fail-fast strict mode:** With `strict=True`, any unexpected prompt, tool argument, or step-order change raises `ReplayMismatchError` immediately.

---

## Governance & Security

- [ARCHITECTURE.md](ARCHITECTURE.md) — System sequence diagram, deterministic boundaries, and latency budgets
- [SECURITY.md](SECURITY.md) — Zero-egress guarantee and security disclosure policy
- [CONTRIBUTING.md](CONTRIBUTING.md) — Development setup and contribution guidelines
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — Community standards
- [docs/LAUNCH_BLOG_DRAFT.md](docs/LAUNCH_BLOG_DRAFT.md) — Deep dive into deterministic agent debugging
- [LICENSE](LICENSE) — Apache License 2.0
