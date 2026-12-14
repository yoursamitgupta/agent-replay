"""CLI tests for agent-replay."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from agent_replay.cli import app
from agent_replay.sdk import replay

runner = CliRunner()


def test_cli_version() -> None:
    res = runner.invoke(app, ["--version"])
    assert res.exit_code == 0
    assert "agent-replay" in res.stdout


def test_cli_demo_json() -> None:
    res = runner.invoke(app, ["demo", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert data["schema_version"] == "1.0"
    assert data["tool"] == "agent-replay"
    assert data["metrics"]["replayed_steps"] == 4
    assert data["metrics"]["diff"]["matched"] == 3
    assert data["metrics"]["diff"]["drifted"] == 1


def test_cli_inspect_and_strict_diff(tmp_path: Path) -> None:
    db1 = tmp_path / "a.cassette.sqlite"
    db2 = tmp_path / "b.cassette.sqlite"
    with replay.record("f", cassette=db1):
        replay.step("tool", "t1", {"k": 1}, lambda: {"v": 1})
    with replay.record("f", cassette=db2):
        replay.step("tool", "t1", {"k": 1}, lambda: {"v": 2})

    insp = runner.invoke(app, ["inspect", str(db1), "--json"])
    assert insp.exit_code == 0
    assert json.loads(insp.stdout)["metrics"]["step_count"] == 1

    diff_res = runner.invoke(app, ["diff", str(db1), str(db2), "--strict", "--json"])
    assert diff_res.exit_code == 1
    assert json.loads(diff_res.stdout)["status"] == "error"
