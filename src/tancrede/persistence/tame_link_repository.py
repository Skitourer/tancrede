"""Stable integer ids for TAME tasks (uuid) and projects (name), and project status (§16)."""

from __future__ import annotations

import sqlite3
from typing import Literal

Kind = Literal["task", "project"]


class TameLinkRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def id_for(self, kind: Kind, key: str) -> int:
        """The id of `key`, created on first sight; ids never change."""
        self._conn.execute(
            "INSERT OR IGNORE INTO tame_links (kind, key) VALUES (?, ?)", (kind, key)
        )
        row = self._conn.execute(
            "SELECT id FROM tame_links WHERE kind = ? AND key = ?", (kind, key)
        ).fetchone()
        return int(row["id"])

    def key_of(self, kind: Kind, link_id: int) -> str | None:
        row = self._conn.execute(
            "SELECT key FROM tame_links WHERE kind = ? AND id = ?", (kind, link_id)
        ).fetchone()
        return str(row["key"]) if row else None

    def local_projects(self) -> list[str]:
        """Projects created in Tancrède: they exist before their first TAME task."""
        rows = self._conn.execute(
            "SELECT key FROM tame_links WHERE kind = 'project' AND status IS NOT NULL"
        ).fetchall()
        return [str(r["key"]) for r in rows]

    def project_state(self, name: str) -> tuple[str | None, int]:
        row = self._conn.execute(
            "SELECT status, stamp FROM tame_links WHERE kind = 'project' AND key = ?", (name,)
        ).fetchone()
        return (row["status"], int(row["stamp"])) if row else (None, 0)

    def set_project_status(self, name: str, status: str) -> None:
        self.id_for("project", name)
        self._conn.execute(
            "UPDATE tame_links SET status = ?, stamp = stamp + 1"
            " WHERE kind = 'project' AND key = ?",
            (status, name),
        )
