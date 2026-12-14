"""Unit tests for deterministic cassette diffing."""

from __future__ import annotations

from pathlib import Path

from agent_replay.cassette import CassetteStore, RecordedStep
from agent_replay.diff import diff_cassettes


def test_diff_detects_status_output_and_missing(tmp_path: Path) -> None:
    base_db = tmp_path / "base.cassette.sqlite"
    cand_db = tmp_path / "cand.cassette.sqlite"

    base_steps = [
        RecordedStep.from_values(
            seq=1,
            kind="llm",
            name="plan",
            input_data={"q": 1},
            output_data={"a": 1},
            latency_ms=10.0,
        ),
        RecordedStep.from_values(
            seq=2,
            kind="tool",
            name="pay",
            input_data={"amt": 50},
            output_data={"ok": True},
            latency_ms=20.0,
        ),
        RecordedStep.from_values(
            seq=3,
            kind="llm",
            name="done",
            input_data={"x": 1},
            output_data={"msg": "ok"},
            latency_ms=5.0,
        ),
    ]
    cand_steps = [
        RecordedStep.from_values(
            seq=1,
            kind="llm",
            name="plan",
            input_data={"q": 1},
            output_data={"a": 1},
            latency_ms=10.0,
        ),
        RecordedStep.from_values(
            seq=2,
            kind="tool",
            name="pay",
            input_data={"amt": 50},
            output_data={"err": "504"},
            latency_ms=20.0,
            status="error",
            error="timeout",
        ),
    ]

    CassetteStore(base_db).save_run("f", base_steps)
    CassetteStore(cand_db).save_run("f", cand_steps)

    summary = diff_cassettes(base_db, cand_db, flow_name="f")
    assert summary.matched == 1
    assert summary.drifted == 1
    assert summary.missing == 1
    assert summary.has_drift is True
    assert [s.verdict for s in summary.steps] == ["MATCH", "STATUS_CHANGE", "MISSING"]
