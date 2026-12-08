"""Versioned notes (SPEC §2 item 2, T-NOTE-01): never rewritten, searchable without model.

Notes go through the same classification filter as documents: a note carrying an
excluded label is refused (R1), so it is never stored, indexed or sent to a model.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from tancrede.adapters.extraction import ExtractedDocument
from tancrede.domain.errors import ExcludedByClassification
from tancrede.domain.notes import Note, NoteRevision
from tancrede.persistence.index_repository import IndexRepository
from tancrede.persistence.note_repository import NoteRepository
from tancrede.policy.classification import ClassificationFilter
from tancrede.services.index_service import NOTE_KIND, chunk_text
from tancrede.services.search_service import SearchService

NOTE_PREFIX = "note:"


def note_ref(note_id: int) -> str:
    return f"{NOTE_PREFIX}{note_id}"


class NoteService:
    def __init__(
        self,
        notes: NoteRepository,
        index: IndexRepository,
        classifier: ClassificationFilter,
        search: SearchService,
    ) -> None:
        self._notes = notes
        self._index = index
        self._classifier = classifier
        self._search = search

    def list(self) -> list[Note]:
        return self._notes.list()

    def get(self, note_id: int) -> Note | None:
        return self._notes.get(note_id)

    def create(self, text: str) -> Note:
        label = self._check(text)
        note = self._notes.create(text)
        self._reindex(note, label)
        return note

    def edit(self, note_id: int, expected_version: int, text: str) -> Note:
        """New version; the previous ones stay readable in `history`."""
        label = self._check(text)
        note = self._notes.update(note_id, expected_version, text)
        self._reindex(note, label)
        return note

    def history(self, note_id: int) -> list[NoteRevision]:
        return self._notes.revisions(note_id)

    def search(self, query: str) -> list[Note]:
        """Local search, no model (T-NOTE-01)."""
        found: list[Note] = []
        for hit in self._search.search(query, limit=50):
            if hit.path_ref.startswith(NOTE_PREFIX):
                note = self._notes.get(int(hit.path_ref.removeprefix(NOTE_PREFIX)))
                if note is not None and note not in found:
                    found.append(note)
        return found

    def _check(self, text: str) -> str | None:
        if not text.strip():
            raise ValueError("a note cannot be empty")
        decision = self._classifier.classify(ExtractedDocument(Path("note"), NOTE_KIND, text))
        if not decision.allowed:
            raise ExcludedByClassification("the note carries an excluded label")
        return decision.label

    def _reindex(self, note: Note, label: str | None) -> None:
        fingerprint = hashlib.sha256(note.text.encode("utf-8")).hexdigest()
        self._index.upsert(note_ref(note.id), NOTE_KIND, label, fingerprint, chunk_text(note.text))
