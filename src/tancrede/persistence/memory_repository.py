"""Facts the person asked Tancrède to remember about them (T-MEM-01).

Stored only from confirmed cards, listed with `/memoire`, forgotten one by one.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tancrede.persistence.database import utc_now


@dataclass(frozen=True)
class MemoryFact:
    id: int
    text: str
    created_at: str


class MemoryRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, text: str) -> MemoryFact:
        cur = self._conn.execute(
            "INSERT INTO memory_facts (text, created_at) VALUES (?, ?)", (text, utc_now())
        )
        return MemoryFact(int(cur.lastrowid or 0), text, utc_now())

    def list(self) -> list[MemoryFact]:
        rows = self._conn.execute(
            "SELECT id, text, created_at FROM memory_facts ORDER BY id"
        ).fetchall()
        return [MemoryFact(int(r["id"]), str(r["text"]), str(r["created_at"])) for r in rows]

    def delete(self, fact_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM memory_facts WHERE id = ?", (fact_id,))
        return cur.rowcount == 1
