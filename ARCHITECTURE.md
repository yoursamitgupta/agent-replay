# Architecture — `agent-replay`

## Overview

`agent-replay` records every LLM call and tool invocation in an agent trajectory into a portable, human-inspectable `.cassette.sqlite` file, enabling `<50 ms` offline time-travel replay and deterministic CI regression diffing.

## System Flow

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Agent / Test Suite
    participant SDK as agent-replay SDK
    participant SQLite as .cassette.sqlite
    participant Live as Live LLM / Tools

    rect rgb(235, 245, 255)
        Note over Agent,Live: Record Mode (@replay.record)
        Agent->>SDK: replay.step(kind, name, input, fn)
        SDK->>Live: Execute live LLM / tool call
        Live-->>SDK: Output + latency + tokens
        SDK->>SQLite: Persist canonical JSON + SHA-256 hashes
    end

    rect rgb(235, 255, 240)
        Note over Agent,SQLite: Offline Playback Mode (replay.playback)
        Agent->>SDK: replay.step(kind, name, input)
        SDK->>SQLite: Load step & verify input_hash (strict=True)
        SQLite-->>Agent: Return recorded output [<1 ms, $0 API cost]
    end
```

## Deterministic vs. Probabilistic Boundaries

| Component | Boundary | Rationale |
| :--- | :--- | :--- |
| **Live Agent Execution** (`record` mode) | **Probabilistic** | Captures real-world non-deterministic LLM & tool responses once. |
| **Cassette Storage & Hashing** (`cassette.py`) | **100% Deterministic** | Canonical sorted JSON + SHA-256 `input_hash` / `output_hash` in SQLite. |
| **Offline Playback & CI Diff** (`sdk.py`, `diff.py`) | **100% Deterministic** | Zero network I/O; strict step-order and input-hash verification. |

## Latency Budget

- **Offline Playback:** `< 5.0 ms` for typical 4–20 step agent trajectories (`< 50 ms` target ceiling).
- **CI Diffing:** `< 10.0 ms` for comparing two SQLite cassettes.

## Failure-Mode Fallbacks

- **Input or Step-Order Drift (`strict=True`):** Raises `ReplayMismatchError` immediately so CI fails fast instead of returning stale data.
- **Missing Cassette:** Raises `ReplayMismatchError` clearly identifying the missing flow/file.
