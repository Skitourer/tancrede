"""Notes and their revisions: every version is kept as a snapshot."""

from __future__ import annotations

import sqlite3

from tancrede.domain.errors import StaleVersion
from tancrede.domain.notes import Note, NoteRevision
from tancrede.persistence.database import transaction, utc_now


class NoteRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, note_id: int) -> Note | None:
        row = self._conn.execute(
            "SELECT id, text, version, created_at, updated_at FROM notes WHERE id = ?", (note_id,)
        ).fetchone()
        return Note(**dict(row)) if row else None

    def list(self) -> list[Note]:
        rows = self._conn.execute(
            "SELECT id, text, version, created_at, updated_at FROM notes"
            " ORDER BY updated_at DESC, id DESC"
        ).fetchall()
        return [Note(**dict(r)) for r in rows]

    def create(self, text: str) -> Note:
        now = utc_now()
        with transaction(self._conn):
            cur = self._conn.execute(
                "INSERT INTO notes (text, version, created_at, updated_at) VALUES (?, 1, ?, ?)",
                (text, now, now),
            )
            note_id = int(cur.lastrowid or 0)
            self._add_revision(note_id, 1, text, now)
        return self._require(note_id)

    def update(self, note_id: int, expected_version: int, text: str) -> Note:
        """New version; older snapshots stay untouched. Refused if the note changed (R3)."""
        now = utc_now()
        with transaction(self._conn):
            cur = self._conn.execute(
                "UPDATE notes SET text = ?, version = version + 1, updated_at = ?"
                " WHERE id = ? AND version = ?",
                (text, now, note_id, expected_version),
            )
            if cur.rowcount != 1:
                raise StaleVersion(f"note {note_id} is no longer at version {expected_version}")
            self._add_revision(note_id, expected_version + 1, text, now)
        return self._require(note_id)

    def revisions(self, note_id: int) -> list[NoteRevision]:
        rows = self._conn.execute(
            "SELECT id, note_id, version, snapshot, created_at FROM note_revisions"
            " WHERE note_id = ? ORDER BY version",
            (note_id,),
        ).fetchall()
        return [NoteRevision(**dict(r)) for r in rows]

    def _add_revision(self, note_id: int, version: int, text: str, now: str) -> None:
        self._conn.execute(
            "INSERT INTO note_revisions (note_id, version, snapshot, created_at)"
            " VALUES (?, ?, ?, ?)",
            (note_id, version, text, now),
        )

    def _require(self, note_id: int) -> Note:
        note = self.get(note_id)
        if note is None:
            raise StaleVersion(f"note {note_id} does not exist")
        return note
