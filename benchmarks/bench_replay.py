"""Reproducible offline replay & diff latency benchmark for agent-replay."""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path

from agent_replay.diff import diff_cassettes
from agent_replay.sdk import replay
from agent_replay.telemetry import build_report


def bench_trajectory(num_steps: int, iterations: int = 50) -> dict[str, float | int | str]:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db1 = tmp / "base.cassette.sqlite"
        db2 = tmp / "cand.cassette.sqlite"

        with replay.record("bench", cassette=db1):
            for i in range(num_steps):
                replay.step("tool", f"step_{i}", {"i": i}, lambda i=i: {"ok": i})

        with replay.record("bench", cassette=db2):
            for i in range(num_steps):
                replay.step("tool", f"step_{i}", {"i": i}, lambda i=i: {"ok": i})

        replay_times: list[float] = []
        diff_times: list[float] = []

        for _ in range(iterations):
            t0 = time.perf_counter()
            with replay.playback("bench", cassette=db1, strict=True):
                for i in range(num_steps):
                    replay.step("tool", f"step_{i}", {"i": i})
            t1 = time.perf_counter()
            _ = diff_cassettes(db1, db2, flow_name="bench")
            t2 = time.perf_counter()

            replay_times.append((t1 - t0) * 1000.0)
            diff_times.append((t2 - t1) * 1000.0)

    sorted_r = sorted(replay_times)
    p95_idx = int(0.95 * len(sorted_r)) - 1
    return {
        "steps": num_steps,
        "replay_median_ms": round(statistics.median(replay_times), 3),
        "replay_p95_ms": round(sorted_r[p95_idx], 3),
        "diff_median_ms": round(statistics.median(diff_times), 3),
    }


def main() -> None:
    t0 = time.perf_counter()
    results = [bench_trajectory(n) for n in (4, 20, 50)]
    duration_ms = (time.perf_counter() - t0) * 1000.0

    lines = [
        "| Trajectory Size | Offline Replay Median (ms) | Offline Replay P95 (ms) | "
        "Diff Median (ms) |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| {r['steps']} steps | {r['replay_median_ms']:.3f} | "
            f"{r['replay_p95_ms']:.3f} | {r['diff_median_ms']:.3f} |"
        )
    print("\n".join(lines))

    out_path = Path(__file__).parent / "results.json"
    out_path.write_text(
        json.dumps(build_report({"benchmarks": results}, duration_ms=duration_ms), indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
