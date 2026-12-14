"""Python SDK for recording and replaying deterministic AI agent trajectories."""

from __future__ import annotations

import contextvars
import functools
import inspect
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from agent_replay.cassette import CassetteStore, RecordedStep, hash_payload

F = TypeVar("F", bound=Callable[..., Any])

_active_ctx: contextvars.ContextVar[ReplayContext | None] = contextvars.ContextVar(
    "agent_replay_active_ctx", default=None
)


class ReplayMismatchError(RuntimeError):
    """Raised in strict playback mode when the live call diverges from the cassette."""


class ReplayContext:
    """Context manager & decorator for recording or replaying an agent flow."""

    def __init__(
        self,
        flow_name: str,
        *,
        mode: str,
        cassette: str | Path | None = None,
        strict: bool = True,
    ) -> None:
        if mode not in ("record", "playback"):
            raise ValueError(f"Invalid mode '{mode}'; expected 'record' or 'playback'")
        self.flow_name = flow_name
        self.mode = mode
        self.cassette_path = Path(cassette or f"{flow_name}.cassette.sqlite")
        self.strict = strict
        self._store = CassetteStore(self.cassette_path)
        self._recorded: list[RecordedStep] = []
        self._playback_steps: list[RecordedStep] = []
        self._cursor = 0
        self._token: contextvars.Token[ReplayContext | None] | None = None

    def __enter__(self) -> ReplayContext:
        if self.mode == "playback":
            self._playback_steps = self._store.load_steps(self.flow_name)
            if not self._playback_steps:
                raise ReplayMismatchError(
                    f"No recorded steps found for '{self.flow_name}' in {self.cassette_path}"
                )
            self._cursor = 0
        else:
            self._recorded = []
        self._token = _active_ctx.set(self)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if self.mode == "record":
                self._store.save_run(self.flow_name, self._recorded)
        finally:
            if self._token is not None:
                _active_ctx.reset(self._token)
                self._token = None

    def __call__(self, fn: F) -> F:
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                with ReplayContext(
                    self.flow_name,
                    mode=self.mode,
                    cassette=self.cassette_path,
                    strict=self.strict,
                ):
                    return await fn(*args, **kwargs)

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(fn)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            with ReplayContext(
                self.flow_name,
                mode=self.mode,
                cassette=self.cassette_path,
                strict=self.strict,
            ):
                return fn(*args, **kwargs)

        return sync_wrapper  # type: ignore[return-value]

    def next_playback_step(self, kind: str, name: str, input_data: Any) -> RecordedStep:
        """Consume and validate the next step during offline playback."""
        if self._cursor >= len(self._playback_steps):
            raise ReplayMismatchError(
                f"Playback exhausted at step #{self._cursor + 1} ({kind}:{name})"
            )
        step = self._playback_steps[self._cursor]
        self._cursor += 1

        if self.strict:
            if (step.kind, step.name) != (kind, name):
                raise ReplayMismatchError(
                    f"Step #{step.seq} mismatch: expected {step.kind}:{step.name}, "
                    f"got {kind}:{name}"
                )
            actual_hash = hash_payload(input_data)
            if step.input_hash != actual_hash:
                raise ReplayMismatchError(
                    f"Step #{step.seq} ({kind}:{name}) input drift: "
                    f"expected {step.input_hash}, got {actual_hash}"
                )
        return step

    def append_recorded_step(self, step: RecordedStep) -> None:
        self._recorded.append(step)

    @property
    def next_seq(self) -> int:
        return len(self._recorded) + 1


class _WrappedCompletions:
    def __init__(self, target: Any) -> None:
        self._target = target

    def create(self, **kwargs: Any) -> Any:
        model = str(kwargs.get("model", "llm"))
        return replay.step(
            kind="llm",
            name=model,
            input_data=kwargs,
            fn=lambda: self._target.create(**kwargs),
        )


class _WrappedChat:
    def __init__(self, target: Any) -> None:
        self.completions = _WrappedCompletions(target.completions)


class _WrappedClient:
    """Transparent wrapper for OpenAI-compatible clients (`client.chat.completions.create`)."""

    def __init__(self, client: Any) -> None:
        self._client = client
        if hasattr(client, "chat"):
            self.chat = _WrappedChat(client.chat)


class _ReplayNamespace:
    """Public entry point (`from agent_replay import replay`)."""

    def record(
        self,
        flow_name: str,
        *,
        cassette: str | Path | None = None,
    ) -> ReplayContext:
        return ReplayContext(flow_name, mode="record", cassette=cassette)

    def playback(
        self,
        flow_name: str,
        *,
        cassette: str | Path | None = None,
        strict: bool = True,
    ) -> ReplayContext:
        return ReplayContext(flow_name, mode="playback", cassette=cassette, strict=strict)

    def current(self) -> ReplayContext | None:
        return _active_ctx.get()

    def step(
        self,
        kind: str,
        name: str,
        input_data: Any,
        fn: Callable[[], Any] | None = None,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> Any:
        """Execute (in record/pass-through mode) or replay (in playback mode) a single step."""
        ctx = _active_ctx.get()
        if ctx is not None and ctx.mode == "playback":
            rec = ctx.next_playback_step(kind, name, input_data)
            return rec.output_data

        if fn is None:
            raise ValueError("`fn` callable is required outside playback mode")

        t0 = time.perf_counter()
        status = "ok"
        error_msg: str | None = None
        output_data: Any = None
        try:
            output_data = fn()
            return output_data
        except Exception as exc:
            status = "error"
            error_msg = f"{type(exc).__name__}: {exc}"
            output_data = {"error": error_msg}
            raise
        finally:
            if ctx is not None and ctx.mode == "record":
                latency_ms = (time.perf_counter() - t0) * 1000.0
                ctx.append_recorded_step(
                    RecordedStep.from_values(
                        seq=ctx.next_seq,
                        kind=kind,
                        name=name,
                        input_data=input_data,
                        output_data=output_data,
                        latency_ms=latency_ms,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        status=status,
                        error=error_msg,
                    )
                )

    async def astep(
        self,
        kind: str,
        name: str,
        input_data: Any,
        fn: Callable[[], Any] | None = None,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> Any:
        """Async variant of `replay.step`."""
        ctx = _active_ctx.get()
        if ctx is not None and ctx.mode == "playback":
            rec = ctx.next_playback_step(kind, name, input_data)
            return rec.output_data

        if fn is None:
            raise ValueError("`fn` callable is required outside playback mode")

        t0 = time.perf_counter()
        status = "ok"
        error_msg: str | None = None
        output_data: Any = None
        try:
            res = fn()
            output_data = await res if inspect.isawaitable(res) else res
            return output_data
        except Exception as exc:
            status = "error"
            error_msg = f"{type(exc).__name__}: {exc}"
            output_data = {"error": error_msg}
            raise
        finally:
            if ctx is not None and ctx.mode == "record":
                latency_ms = (time.perf_counter() - t0) * 1000.0
                ctx.append_recorded_step(
                    RecordedStep.from_values(
                        seq=ctx.next_seq,
                        kind=kind,
                        name=name,
                        input_data=input_data,
                        output_data=output_data,
                        latency_ms=latency_ms,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        status=status,
                        error=error_msg,
                    )
                )

    def wrap_client(self, client: Any) -> _WrappedClient:
        """Wrap an OpenAI-compatible client for automatic LLM step recording/playback."""
        return _WrappedClient(client)


replay = _ReplayNamespace()
