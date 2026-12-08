"""Evaluation journal storage (SPEC §10): one `EvalRecord` per routed model call."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class EvalRecord:
    id: int
    task_kind: str
    gateway: str
    model: str
    prompt: str
    response: str
    latency_ms: int
    created_at: str
    rating: int | None


class EvalRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(
        self, task_kind: str, gateway: str, model: str, prompt: str, response: str, latency_ms: int
    ) -> int:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        cur = self._conn.execute(
            "INSERT INTO eval_records"
            " (task_kind, gateway, model, prompt, response, latency_ms, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (task_kind, gateway, model, prompt, response, latency_ms, now),
        )
        return int(cur.lastrowid or 0)

    def count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM eval_records").fetchone()[0])

    def list(self) -> list[EvalRecord]:
        rows = self._conn.execute(
            "SELECT id, task_kind, gateway, model, prompt, response, latency_ms, created_at,"
            " rating FROM eval_records ORDER BY id"
        ).fetchall()
        return [EvalRecord(**dict(r)) for r in rows]
