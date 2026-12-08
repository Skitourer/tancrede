"""Versioned free notes: the original is never rewritten (SPEC §2 item 2)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Note:
    id: int
    text: str
    version: int
    created_at: str
    updated_at: str

    @property
    def title(self) -> str:
        """First non-empty line, for lists."""
        return next((line.strip() for line in self.text.splitlines() if line.strip()), "")


@dataclass(frozen=True)
class NoteRevision:
    id: int
    note_id: int
    version: int
    snapshot: str
    created_at: str
