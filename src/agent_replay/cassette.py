"""Portable SQLite cassette store for deterministic agent trajectories."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    flow_name TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    flow_name TEXT NOT NULL,
    seq INTEGER NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    input_json TEXT NOT NULL,
    output_json TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    output_hash TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    error TEXT,
    FOREIGN KEY (flow_name) REFERENCES runs(flow_name) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_steps_flow_seq ON steps(flow_name, seq);
"""


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for hashing and inspection."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def hash_payload(data: Any) -> str:
    """Return a short SHA-256 hex digest of a canonicalized payload."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class RecordedStep:
    """A single recorded LLM or tool step inside a cassette."""

    seq: int
    kind: str
    name: str
    input_data: Any
    output_data: Any
    input_hash: str
    output_hash: str
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    status: str = "ok"
    error: str | None = None

    @classmethod
    def from_values(
        cls,
        *,
        seq: int,
        kind: str,
        name: str,
        input_data: Any,
        output_data: Any,
        latency_ms: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        status: str = "ok",
        error: str | None = None,
    ) -> RecordedStep:
        return cls(
            seq=seq,
            kind=kind,
            name=name,
            input_data=input_data,
            output_data=output_data,
            input_hash=hash_payload(input_data),
            output_hash=hash_payload(output_data),
            latency_ms=round(latency_ms, 3),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            status=status,
            error=error,
        )


class CassetteStore:
    """Reads and writes portable `.cassette.sqlite` files."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def save_run(
        self,
        flow_name: str,
        steps: list[RecordedStep],
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Persist a complete run for `flow_name`, replacing any previous run with that name."""
        now_utc = datetime.now(UTC).isoformat()
        meta_json = canonical_json(metadata or {})
        with self._connect() as conn:
            conn.execute("DELETE FROM steps WHERE flow_name = ?", (flow_name,))
            conn.execute(
                "INSERT OR REPLACE INTO runs (flow_name, created_at_utc, metadata_json) "
                "VALUES (?, ?, ?)",
                (flow_name, now_utc, meta_json),
            )
            conn.executemany(
                """
                INSERT INTO steps (
                    flow_name, seq, kind, name, input_json, output_json,
                    input_hash, output_hash, latency_ms, prompt_tokens,
                    completion_tokens, status, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        flow_name,
                        s.seq,
                        s.kind,
                        s.name,
                        canonical_json(s.input_data),
                        canonical_json(s.output_data),
                        s.input_hash,
                        s.output_hash,
                        s.latency_ms,
                        s.prompt_tokens,
                        s.completion_tokens,
                        s.status,
                        s.error,
                    )
                    for s in steps
                ],
            )

    def list_flows(self) -> list[str]:
        """Return all flow names recorded in this cassette."""
        with self._connect() as conn:
            rows = conn.execute("SELECT flow_name FROM runs ORDER BY created_at_utc").fetchall()
        return [str(r["flow_name"]) for r in rows]

    def load_steps(self, flow_name: str | None = None) -> list[RecordedStep]:
        """Load recorded steps for `flow_name` (or the first recorded flow if None)."""
        with self._connect() as conn:
            target_flow = flow_name
            if target_flow is None:
                row = conn.execute(
                    "SELECT flow_name FROM runs ORDER BY created_at_utc LIMIT 1"
                ).fetchone()
                if row is None:
                    return []
                target_flow = str(row["flow_name"])

            rows = conn.execute(
                "SELECT * FROM steps WHERE flow_name = ? ORDER BY seq ASC",
                (target_flow,),
            ).fetchall()

        return [
            RecordedStep(
                seq=int(r["seq"]),
                kind=str(r["kind"]),
                name=str(r["name"]),
                input_data=json.loads(r["input_json"]),
                output_data=json.loads(r["output_json"]),
                input_hash=str(r["input_hash"]),
                output_hash=str(r["output_hash"]),
                latency_ms=float(r["latency_ms"]),
                prompt_tokens=int(r["prompt_tokens"]),
                completion_tokens=int(r["completion_tokens"]),
                status=str(r["status"]),
                error=r["error"],
            )
            for r in rows
        ]

    def mutate_step(
        self,
        flow_name: str,
        seq: int,
        *,
        output_data: Any,
        status: str = "ok",
        error: str | None = None,
    ) -> None:
        """Mutate a specific recorded step in place (used for fault injection & time-travel)."""
        out_json = canonical_json(output_data)
        out_hash = hash_payload(output_data)
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE steps
                SET output_json = ?, output_hash = ?, status = ?, error = ?
                WHERE flow_name = ? AND seq = ?
                """,
                (out_json, out_hash, status, error, flow_name, seq),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Step seq={seq} not found for flow '{flow_name}'")
