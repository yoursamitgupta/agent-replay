"""Typer CLI for agent-replay: demo, inspect, and diff."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent_replay import __version__
from agent_replay.cassette import CassetteStore
from agent_replay.diff import diff_cassettes
from agent_replay.sdk import replay
from agent_replay.telemetry import build_report

app = typer.Typer(
    name="agent-replay",
    help="Deterministic flight recorder & time-travel debugger for AI agents.",
    no_args_is_help=True,
)
console = Console()

_VERDICT_STYLE = {
    "MATCH": "green",
    "OUTPUT_DRIFT": "yellow",
    "INPUT_DRIFT": "magenta",
    "STATUS_CHANGE": "bold red",
    "MISSING": "red",
    "ADDED": "cyan",
}


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"agent-replay {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show version and exit.",
        ),
    ] = False,
) -> None:
    """agent-replay CLI."""


def _run_simulated_checkout_agent(cassette_path: Path) -> None:
    """Record a realistic 4-step tool-calling agent trajectory."""

    @replay.record("checkout_flow", cassette=cassette_path)
    def run_flow() -> None:
        replay.step(
            "llm",
            "gpt-4o-mini",
            {"prompt": "Plan checkout for SKU-42 qty=2"},
            lambda: {"plan": ["check_inventory", "charge_payment", "confirm_order"]},
            prompt_tokens=84,
            completion_tokens=32,
        )
        replay.step(
            "tool",
            "check_inventory",
            {"sku": "SKU-42", "qty": 2},
            lambda: {"available": True, "warehouse": "BLR-1"},
        )
        replay.step(
            "tool",
            "charge_payment",
            {"amount_inr": 2499, "method": "upi"},
            lambda: {"tx_id": "tx_99182", "captured": True},
        )
        replay.step(
            "llm",
            "gpt-4o-mini",
            {"prompt": "Confirm order tx_99182"},
            lambda: {"message": "Order confirmed! Dispatched from BLR-1."},
            prompt_tokens=110,
            completion_tokens=18,
        )

    run_flow()


def _render_diff_table(summary_steps: list, title: str) -> Table:
    table = Table(title=title, show_lines=True, header_style="bold cyan")
    table.add_column("#", justify="right", style="dim", no_wrap=True)
    table.add_column("Kind", style="bold", no_wrap=True)
    table.add_column("Step Name", no_wrap=True)
    table.add_column("Verdict", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Details", overflow="fold")

    for s in summary_steps:
        style = _VERDICT_STYLE.get(s.verdict, "white")
        base_st = s.baseline_status or "-"
        cand_st = s.candidate_status or "-"
        table.add_row(
            str(s.seq),
            s.kind,
            s.name,
            f"[{style}]{s.verdict}[/{style}]",
            f"{base_st} → {cand_st}",
            s.details,
        )
    return table


@app.command()
def demo(
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable v1 JSON report.")
    ] = False,
) -> None:
    """Record a 4-step trajectory, inject a step #3 failure, and replay offline in <50ms."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        baseline_db = tmp / "demo.cassette.sqlite"
        candidate_db = tmp / "demo_mutated.cassette.sqlite"

        _run_simulated_checkout_agent(baseline_db)
        shutil.copy2(baseline_db, candidate_db)

        # Mutate step #3 in candidate to simulate a payment gateway failure
        CassetteStore(candidate_db).mutate_step(
            "checkout_flow",
            seq=3,
            output_data={"error": "PaymentGatewayTimeout: upstream 504"},
            status="error",
            error="PaymentGatewayTimeout: upstream 504",
        )

        # Offline time-travel replay of mutated trajectory
        t0 = time.perf_counter()
        replayed_outputs: list[dict] = []
        with replay.playback("checkout_flow", cassette=candidate_db, strict=True):
            replayed_outputs.append(
                replay.step("llm", "gpt-4o-mini", {"prompt": "Plan checkout for SKU-42 qty=2"})
            )
            replayed_outputs.append(
                replay.step("tool", "check_inventory", {"sku": "SKU-42", "qty": 2})
            )
            replayed_outputs.append(
                replay.step("tool", "charge_payment", {"amount_inr": 2499, "method": "upi"})
            )
            replayed_outputs.append(
                replay.step("llm", "gpt-4o-mini", {"prompt": "Confirm order tx_99182"})
            )
        replay_ms = (time.perf_counter() - t0) * 1000.0

        summary = diff_cassettes(baseline_db, candidate_db, flow_name="checkout_flow")

    if json_output:
        report = build_report(
            metrics={
                "replay_ms": round(replay_ms, 3),
                "replayed_steps": len(replayed_outputs),
                "diff": summary.to_dict(),
            },
            duration_ms=replay_ms,
        )
        typer.echo(json.dumps(report, indent=2))
        return

    console.print(
        _render_diff_table(
            summary.steps,
            "agent-replay Live Demo (4-Step Offline Time-Travel & Fault Diff)",
        )
    )
    console.print(
        Panel.fit(
            f"[bold green]Offline Replay:[/bold green] {replay_ms:.2f} ms  |  "
            f"[bold green]Matched:[/bold green] {summary.matched}/{summary.total_steps}  |  "
            f"[bold red]Drifted:[/bold red] {summary.drifted} (Step #3 fault isolated)",
            border_style="cyan",
        )
    )


@app.command("inspect")
def inspect_cmd(
    cassette: Annotated[Path, typer.Argument(help="Path to .cassette.sqlite file.")],
    flow: Annotated[str | None, typer.Option("--flow", help="Flow name to inspect.")] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable v1 JSON report.")
    ] = False,
) -> None:
    """Inspect recorded steps, latencies, and token counts in a SQLite cassette."""
    if not cassette.exists():
        raise typer.BadParameter(f"Cassette not found: {cassette}")

    t0 = time.perf_counter()
    store = CassetteStore(cassette)
    steps = store.load_steps(flow)
    duration_ms = (time.perf_counter() - t0) * 1000.0

    total_prompt = sum(s.prompt_tokens for s in steps)
    total_completion = sum(s.completion_tokens for s in steps)

    if json_output:
        report = build_report(
            metrics={
                "flows": store.list_flows(),
                "step_count": len(steps),
                "total_prompt_tokens": total_prompt,
                "total_completion_tokens": total_completion,
                "steps": [
                    {
                        "seq": s.seq,
                        "kind": s.kind,
                        "name": s.name,
                        "status": s.status,
                        "latency_ms": s.latency_ms,
                        "input_hash": s.input_hash,
                        "output_hash": s.output_hash,
                    }
                    for s in steps
                ],
            },
            duration_ms=duration_ms,
        )
        typer.echo(json.dumps(report, indent=2))
        return

    table = Table(title=f"Cassette: {cassette.name} ({len(steps)} steps)")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Kind", style="bold")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Latency (ms)", justify="right")
    table.add_column("Tokens (P/C)", justify="right")
    table.add_column("Input Hash", style="dim")

    for s in steps:
        st_style = "green" if s.status == "ok" else "red"
        table.add_row(
            str(s.seq),
            s.kind,
            s.name,
            f"[{st_style}]{s.status}[/{st_style}]",
            f"{s.latency_ms:.3f}",
            f"{s.prompt_tokens}/{s.completion_tokens}",
            s.input_hash[:10],
        )
    console.print(table)


@app.command()
def diff(
    baseline: Annotated[Path, typer.Argument(help="Baseline .cassette.sqlite file.")],
    candidate: Annotated[Path, typer.Argument(help="Candidate .cassette.sqlite file.")],
    flow: Annotated[str | None, typer.Option("--flow", help="Flow name to compare.")] = None,
    strict: Annotated[
        bool, typer.Option("--strict", help="Exit with code 1 if any drift is detected.")
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable v1 JSON report.")
    ] = False,
) -> None:
    """Compare two SQLite cassettes deterministically for CI regression gating."""
    for p in (baseline, candidate):
        if not p.exists():
            raise typer.BadParameter(f"Cassette not found: {p}")

    t0 = time.perf_counter()
    summary = diff_cassettes(baseline, candidate, flow_name=flow)
    duration_ms = (time.perf_counter() - t0) * 1000.0

    if json_output:
        report = build_report(
            metrics=summary.to_dict(),
            duration_ms=duration_ms,
            status="error" if (strict and summary.has_drift) else "ok",
        )
        typer.echo(json.dumps(report, indent=2))
    else:
        console.print(_render_diff_table(summary.steps, "agent-replay Deterministic Diff"))

    if strict and summary.has_drift:
        raise typer.Exit(code=1)
