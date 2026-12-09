"""Personality versions (SPEC §15): every change is a new row; the last one is current."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tancrede.domain.personality import DEFAULT, PersonalityProfile
from tancrede.persistence.database import utc_now


@dataclass(frozen=True)
class PersonalityVersion:
    id: int
    profile: PersonalityProfile
    source: str  # "command", "card", "reset", "undo"
    created_at: str


class PersonalityRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def current(self) -> PersonalityProfile:
        versions = self.history(limit=1)
        return versions[0].profile if versions else DEFAULT

    def save(self, profile: PersonalityProfile, source: str) -> PersonalityVersion:
        now = utc_now()
        cur = self._conn.execute(
            "INSERT INTO personality_versions (profile, source, created_at) VALUES (?, ?, ?)",
            (profile.to_json(), source, now),
        )
        return PersonalityVersion(int(cur.lastrowid or 0), profile, source, now)

    def history(self, limit: int = 20) -> list[PersonalityVersion]:
        """Most recent first."""
        rows = self._conn.execute(
            "SELECT id, profile, source, created_at FROM personality_versions"
            " ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            PersonalityVersion(r[0], PersonalityProfile.from_json(r[1]), r[2], r[3]) for r in rows
        ]
