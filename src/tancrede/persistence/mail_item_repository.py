"""Short ids of indexed emails → Outlook EntryIDs (issue #37); never sent to a model."""

from __future__ import annotations

import sqlite3

from tancrede.persistence.database import transaction


class MailItemRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def entry_id(self, digest: str) -> str | None:
        row = self._row(digest)
        return str(row["entry_id"]) if row else None

    def reference(self, digest: str) -> str | None:
        """Source name of the email (date, sender, subject), shown on its cards."""
        row = self._row(digest)
        return str(row["reference"]) if row else None

    def replace_all(self, items: dict[str, tuple[str, str]]) -> None:
        """The emails now in the index (id → EntryID, source name); others are forgotten."""
        with transaction(self._conn):
            self._conn.execute("DELETE FROM mail_items")
            self._conn.executemany(
                "INSERT INTO mail_items (digest, entry_id, reference) VALUES (?, ?, ?)",
                [(digest, entry, reference) for digest, (entry, reference) in items.items()],
            )

    def _row(self, digest: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT entry_id, reference FROM mail_items WHERE digest = ?", (digest,)
        ).fetchone()
