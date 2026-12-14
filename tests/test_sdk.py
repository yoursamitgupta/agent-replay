"""Unit tests for agent-replay SDK (record, playback, async, wrap_client, strict mode)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_replay import ReplayMismatchError, replay


def test_record_and_offline_playback(tmp_path: Path) -> None:
    cassette = tmp_path / "flow.cassette.sqlite"
    calls = {"count": 0}

    @replay.record("calc_flow", cassette=cassette)
    def run_live() -> int:
        def compute() -> int:
            calls["count"] += 1
            return 42

        return replay.step("tool", "compute", {"x": 21}, compute)

    assert run_live() == 42
    assert calls["count"] == 1

    # Playback must NOT invoke live callable
    with replay.playback("calc_flow", cassette=cassette, strict=True):
        result = replay.step("tool", "compute", {"x": 21})
    assert result == 42
    assert calls["count"] == 1


def test_strict_playback_raises_on_input_drift(tmp_path: Path) -> None:
    cassette = tmp_path / "drift.cassette.sqlite"
    with replay.record("flow", cassette=cassette):
        replay.step("tool", "lookup", {"id": 1}, lambda: {"ok": True})

    with replay.playback("flow", cassette=cassette, strict=True):
        with pytest.raises(ReplayMismatchError, match="input drift"):
            replay.step("tool", "lookup", {"id": 2})


@pytest.mark.asyncio
async def test_async_decorator_and_astep(tmp_path: Path) -> None:
    cassette = tmp_path / "async.cassette.sqlite"

    @replay.record("async_flow", cassette=cassette)
    async def run_async() -> str:
        async def fetch() -> str:
            return "pong"

        return await replay.astep("tool", "ping", {"q": 1}, fetch)

    assert await run_async() == "pong"

    with replay.playback("async_flow", cassette=cassette, strict=True):
        out = await replay.astep("tool", "ping", {"q": 1})
    assert out == "pong"


def test_wrap_client_records_and_replays(tmp_path: Path) -> None:
    cassette = tmp_path / "client.cassette.sqlite"
    invocations = {"n": 0}

    def fake_create(**kwargs: object) -> dict[str, object]:
        invocations["n"] += 1
        return {"id": "cmpl-1", "model": kwargs.get("model"), "text": "hello"}

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    )
    wrapped = replay.wrap_client(fake_client)

    with replay.record("llm_flow", cassette=cassette):
        res1 = wrapped.chat.completions.create(
            model="gpt-4o-mini", messages=[{"role": "user", "content": "hi"}]
        )
    assert res1["text"] == "hello"
    assert invocations["n"] == 1

    with replay.playback("llm_flow", cassette=cassette, strict=True):
        res2 = wrapped.chat.completions.create(
            model="gpt-4o-mini", messages=[{"role": "user", "content": "hi"}]
        )
    assert res2["text"] == "hello"
    assert invocations["n"] == 1
