"""Deterministic step-by-step cassette diffing engine."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_replay.cassette import CassetteStore, RecordedStep


@dataclass(frozen=True, slots=True)
class StepDiff:
    """Diff verdict for a single trajectory step."""

    seq: int
    kind: str
    name: str
    verdict: str  # MATCH | INPUT_DRIFT | OUTPUT_DRIFT | STATUS_CHANGE | MISSING | ADDED
    details: str
    baseline_status: str | None
    candidate_status: str | None
    baseline_latency_ms: float | None
    candidate_latency_ms: float | None


@dataclass(frozen=True, slots=True)
class DiffSummary:
    """Aggregated diff result between two cassettes."""

    total_steps: int
    matched: int
    drifted: int
    missing: int
    added: int
    steps: list[StepDiff]

    @property
    def has_drift(self) -> bool:
        return (self.drifted + self.missing + self.added) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_steps": self.total_steps,
            "matched": self.matched,
            "drifted": self.drifted,
            "missing": self.missing,
            "added": self.added,
            "has_drift": self.has_drift,
            "steps": [
                {
                    "seq": s.seq,
                    "kind": s.kind,
                    "name": s.name,
                    "verdict": s.verdict,
                    "details": s.details,
                    "baseline_status": s.baseline_status,
                    "candidate_status": s.candidate_status,
                    "baseline_latency_ms": s.baseline_latency_ms,
                    "candidate_latency_ms": s.candidate_latency_ms,
                }
                for s in self.steps
            ],
        }


def _compare_pair(base: RecordedStep, cand: RecordedStep) -> StepDiff:
    if (base.kind, base.name) != (cand.kind, cand.name):
        return StepDiff(
            seq=base.seq,
            kind=cand.kind,
            name=cand.name,
            verdict="INPUT_DRIFT",
            details=f"Expected {base.kind}:{base.name}, got {cand.kind}:{cand.name}",
            baseline_status=base.status,
            candidate_status=cand.status,
            baseline_latency_ms=base.latency_ms,
            candidate_latency_ms=cand.latency_ms,
        )
    if base.input_hash != cand.input_hash:
        return StepDiff(
            seq=base.seq,
            kind=cand.kind,
            name=cand.name,
            verdict="INPUT_DRIFT",
            details=f"Input hash changed ({base.input_hash[:8]} -> {cand.input_hash[:8]})",
            baseline_status=base.status,
            candidate_status=cand.status,
            baseline_latency_ms=base.latency_ms,
            candidate_latency_ms=cand.latency_ms,
        )
    if base.status != cand.status:
        err_note = f" ({cand.error})" if cand.error else ""
        return StepDiff(
            seq=base.seq,
            kind=cand.kind,
            name=cand.name,
            verdict="STATUS_CHANGE",
            details=f"Status {base.status} -> {cand.status}{err_note}",
            baseline_status=base.status,
            candidate_status=cand.status,
            baseline_latency_ms=base.latency_ms,
            candidate_latency_ms=cand.latency_ms,
        )
    if base.output_hash != cand.output_hash:
        return StepDiff(
            seq=base.seq,
            kind=cand.kind,
            name=cand.name,
            verdict="OUTPUT_DRIFT",
            details=f"Output hash changed ({base.output_hash[:8]} -> {cand.output_hash[:8]})",
            baseline_status=base.status,
            candidate_status=cand.status,
            baseline_latency_ms=base.latency_ms,
            candidate_latency_ms=cand.latency_ms,
        )
    return StepDiff(
        seq=base.seq,
        kind=cand.kind,
        name=cand.name,
        verdict="MATCH",
        details="Exact deterministic match",
        baseline_status=base.status,
        candidate_status=cand.status,
        baseline_latency_ms=base.latency_ms,
        candidate_latency_ms=cand.latency_ms,
    )


def diff_cassettes(
    baseline_path: str | Path,
    candidate_path: str | Path,
    *,
    flow_name: str | None = None,
) -> DiffSummary:
    """Compare two `.cassette.sqlite` files step-by-step."""
    base_steps = CassetteStore(baseline_path).load_steps(flow_name)
    cand_steps = CassetteStore(candidate_path).load_steps(flow_name)

    max_len = max(len(base_steps), len(cand_steps))
    diffs: list[StepDiff] = []
    matched = drifted = missing = added = 0

    for idx in range(max_len):
        if idx < len(base_steps) and idx < len(cand_steps):
            d = _compare_pair(base_steps[idx], cand_steps[idx])
            if d.verdict == "MATCH":
                matched += 1
            else:
                drifted += 1
            diffs.append(d)
        elif idx < len(base_steps):
            b = base_steps[idx]
            missing += 1
            diffs.append(
                StepDiff(
                    seq=b.seq,
                    kind=b.kind,
                    name=b.name,
                    verdict="MISSING",
                    details="Step missing in candidate trajectory",
                    baseline_status=b.status,
                    candidate_status=None,
                    baseline_latency_ms=b.latency_ms,
                    candidate_latency_ms=None,
                )
            )
        else:
            c = cand_steps[idx]
            added += 1
            diffs.append(
                StepDiff(
                    seq=c.seq,
                    kind=c.kind,
                    name=c.name,
                    verdict="ADDED",
                    details="New step added in candidate trajectory",
                    baseline_status=None,
                    candidate_status=c.status,
                    baseline_latency_ms=None,
                    candidate_latency_ms=c.latency_ms,
                )
            )

    return DiffSummary(
        total_steps=max_len,
        matched=matched,
        drifted=drifted,
        missing=missing,
        added=added,
        steps=diffs,
    )
