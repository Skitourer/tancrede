"""Consent to style learning (SPEC §15, T-STYLE-01): off until the person says yes."""

from __future__ import annotations

import sqlite3

from tancrede.persistence.database import utc_now


class StyleConsentRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def granted(self) -> bool:
        row = self._conn.execute("SELECT granted FROM style_consent WHERE id = 1").fetchone()
        return bool(row and row[0])

    def set(self, granted: bool) -> None:
        self._conn.execute(
            "INSERT INTO style_consent (id, granted, changed_at) VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET granted = excluded.granted,"
            " changed_at = excluded.changed_at",
            (int(granted), utc_now()),
        )
