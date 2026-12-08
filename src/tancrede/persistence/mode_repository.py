"""Recorded mode changes (SPEC §4): the last one is the confirmed mode."""

from __future__ import annotations

import sqlite3
from typing import cast

from tancrede.domain.modes import Mode, ModeChange
from tancrede.persistence.database import utc_now


class ModeRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def current(self) -> Mode | None:
        """Last confirmed mode; None before the first launch."""
        row = self._conn.execute(
            "SELECT to_mode FROM mode_changes ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return cast(Mode, row[0]) if row else None

    def record(self, from_mode: Mode | None, to_mode: Mode) -> ModeChange:
        now = utc_now()
        cur = self._conn.execute(
            "INSERT INTO mode_changes (from_mode, to_mode, confirmed_at) VALUES (?, ?, ?)",
            (from_mode, to_mode, now),
        )
        return ModeChange(int(cur.lastrowid or 0), from_mode, to_mode, now)

    def history(self) -> list[ModeChange]:
        rows = self._conn.execute(
            "SELECT id, from_mode, to_mode, confirmed_at FROM mode_changes ORDER BY id"
        ).fetchall()
        return [ModeChange(r[0], r[1], r[2], r[3]) for r in rows]
