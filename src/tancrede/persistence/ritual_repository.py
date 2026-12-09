"""Rituals already shown, by kind (SPEC §14): one opening ritual per period."""

from __future__ import annotations

import sqlite3
from datetime import date

from tancrede.domain.rituals import RitualKind


class RitualRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def shown(self) -> dict[RitualKind, date]:
        rows = self._conn.execute("SELECT kind, shown_on FROM ritual_runs").fetchall()
        return {
            RitualKind(r["kind"]): date.fromisoformat(r["shown_on"])
            for r in rows
            if r["kind"] in {kind.value for kind in RitualKind}
        }

    def mark(self, kind: RitualKind, day: date) -> None:
        self._conn.execute(
            "INSERT INTO ritual_runs (kind, shown_on) VALUES (?, ?)"
            " ON CONFLICT (kind) DO UPDATE SET shown_on = excluded.shown_on",
            (kind.value, day.isoformat()),
        )
