"""Kept conversations (SPEC §2 item 13): messages of the user and of the assistant."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tancrede.persistence.database import transaction, utc_now


@dataclass(frozen=True)
class StoredMessage:
    role: str  # "user" or "assistant"
    content: str
    created_at: str


class ConversationRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def latest(self) -> int | None:
        row = self._conn.execute("SELECT MAX(id) FROM conversations").fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def start(self) -> int:
        cur = self._conn.execute("INSERT INTO conversations (started_at) VALUES (?)", (utc_now(),))
        return int(cur.lastrowid or 0)

    def add(self, conversation_id: int, role: str, content: str) -> None:
        self._conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (conversation_id, role, content, utc_now()),
        )

    def recent(self, conversation_id: int, limit: int) -> list[StoredMessage]:
        """The last `limit` messages, oldest first."""
        rows = self._conn.execute(
            "SELECT role, content, created_at FROM messages WHERE conversation_id = ?"
            " ORDER BY id DESC LIMIT ?",
            (conversation_id, limit),
        ).fetchall()
        return [StoredMessage(r[0], r[1], r[2]) for r in reversed(rows)]

    def visible(self, conversation_id: int, limit: int) -> list[StoredMessage]:
        """The last `limit` messages still on screen (after the last `/effacer`)."""
        rows = self._conn.execute(
            "SELECT m.role, m.content, m.created_at FROM messages m"
            " JOIN conversations c ON c.id = m.conversation_id"
            " WHERE m.conversation_id = ? AND m.id > c.cleared_after"
            " ORDER BY m.id DESC LIMIT ?",
            (conversation_id, limit),
        ).fetchall()
        return [StoredMessage(r[0], r[1], r[2]) for r in reversed(rows)]

    def clear_screen(self, conversation_id: int) -> None:
        """Messages so far are no longer shown; they stay stored and sent as history."""
        self._conn.execute(
            "UPDATE conversations SET cleared_after ="
            " (SELECT COALESCE(MAX(id), 0) FROM messages WHERE conversation_id = ?)"
            " WHERE id = ?",
            (conversation_id, conversation_id),
        )

    def forget(self, conversation_id: int) -> None:
        """User request: the conversation and its messages are deleted."""
        with transaction(self._conn):
            self._conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            self._conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
