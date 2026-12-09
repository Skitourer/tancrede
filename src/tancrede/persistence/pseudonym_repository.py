"""Table of pseudonyms (SPEC §5): stays in the profile database, never sent to a model."""

from __future__ import annotations

import sqlite3

from tancrede.policy.pseudonyms import Kind


class PseudonymRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def token_id(self, kind: Kind, key: str, value: str) -> int:
        self._conn.execute(
            "INSERT OR IGNORE INTO pseudonyms (kind, key, value) VALUES (?, ?, ?)",
            (kind, key, value),
        )
        row = self._conn.execute(
            "SELECT id FROM pseudonyms WHERE kind = ? AND key = ?", (kind, key)
        ).fetchone()
        return int(row["id"])

    def has_key(self, kind: Kind, key: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM pseudonyms WHERE kind = ? AND key = ?", (kind, key)
        ).fetchone()
        return row is not None

    def value_of(self, kind: Kind, token_id: int) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM pseudonyms WHERE kind = ? AND id = ?", (kind, token_id)
        ).fetchone()
        return str(row["value"]) if row else None

    def names(self) -> list[str]:
        rows = self._conn.execute("SELECT value FROM pseudonyms WHERE kind = 'person'")
        return [str(r["value"]) for r in rows]
