"""T-NOTE-01: entry, edit, search without model; the original is kept, versions listed."""

from __future__ import annotations

import json
import sqlite3

import pytest

from tancrede.config.settings import LabelRule
from tancrede.domain.errors import ExcludedByClassification, StaleVersion
from tancrede.persistence.index_repository import IndexRepository
from tancrede.persistence.note_repository import NoteRepository
from tancrede.policy.classification import ClassificationFilter
from tancrede.services.note_service import NoteService
from tancrede.services.search_service import SearchService
from tests.conftest import SYNTHETIC

REVISIONS = [
    r["text"]
    for r in json.loads((SYNTHETIC / "notes" / "note_revisions.json").read_text("utf-8"))[
        "revisions"
    ]
]


@pytest.fixture
def notes(memory_db: sqlite3.Connection) -> NoteService:
    index = IndexRepository(memory_db)
    classifier = ClassificationFilter([LabelRule(name="FICTIVE-SECRET")])
    return NoteService(NoteRepository(memory_db), index, classifier, SearchService(index))


def test_t_note_01_versions_and_original_kept(notes: NoteService) -> None:
    note = notes.create(REVISIONS[0])
    for text in REVISIONS[1:]:
        note = notes.edit(note.id, note.version, text)
    assert note.version == 3 and note.text == REVISIONS[2]
    history = notes.history(note.id)
    assert [r.version for r in history] == [1, 2, 3]
    assert [r.snapshot for r in history] == REVISIONS  # original never rewritten


def test_t_note_01_local_search_follows_latest_version(notes: NoteService) -> None:
    note = notes.create(REVISIONS[0])
    assert notes.search("spare bench Helios") == [note]
    edited = notes.edit(note.id, note.version, "Lunch with the Corvid Labs team (fictitious).")
    assert notes.search("spare bench Helios") == []
    assert notes.search("Corvid lunch") == [edited]


def test_stale_edit_is_refused(notes: NoteService) -> None:
    note = notes.create(REVISIONS[0])
    notes.edit(note.id, note.version, REVISIONS[1])
    with pytest.raises(StaleVersion):
        notes.edit(note.id, note.version, "lost update")
    assert [r.snapshot for r in notes.history(note.id)] == REVISIONS[:2]


def test_note_with_excluded_label_is_never_stored(notes: NoteService) -> None:
    with pytest.raises(ExcludedByClassification):
        notes.create("FICTIVE-SECRET\nHelios budget")
    assert notes.list() == [] and notes.search("Helios budget") == []
    note = notes.create("Helios kickoff")
    with pytest.raises(ExcludedByClassification):
        notes.edit(note.id, note.version, "Helios kickoff FICTIVE-SECRET")
    assert notes.get(note.id) == note


def test_empty_note_is_refused(notes: NoteService) -> None:
    with pytest.raises(ValueError):
        notes.create("   \n")
