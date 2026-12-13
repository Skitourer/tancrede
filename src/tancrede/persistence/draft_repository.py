"""Drafts Tancrède saved in Outlook, by content, so that sending the same mail sends
that draft instead of a second one; never sent to a model."""

from __future__ import annotations

import sqlite3


class DraftRepository:
    """Single statements, no transaction of their own: they run inside the confirmation's."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def remember(self, fingerprint: str, entry_id: str) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO saved_drafts (fingerprint, entry_id) VALUES (?, ?)",
            (fingerprint, entry_id),
        )

    def find(self, fingerprint: str) -> str | None:
        row = self._conn.execute(
            "SELECT entry_id FROM saved_drafts WHERE fingerprint = ?", (fingerprint,)
        ).fetchone()
        return str(row["entry_id"]) if row else None

    def forget(self, fingerprint: str) -> None:
        self._conn.execute("DELETE FROM saved_drafts WHERE fingerprint = ?", (fingerprint,))
