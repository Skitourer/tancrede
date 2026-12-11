from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from tancrede.persistence.database import MIGRATIONS, open_database, schema_version, transaction
from tancrede.persistence.eval_repository import EvalRepository
from tancrede.persistence.index_repository import Chunk, IndexRepository


def test_migrations_reach_latest_version_and_are_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "t.db"
    conn = open_database(db)
    assert schema_version(conn) == len(MIGRATIONS)
    conn.close()
    conn = open_database(db)
    assert schema_version(conn) == len(MIGRATIONS)
    conn.close()


def test_upsert_versions_and_search(memory_db: sqlite3.Connection) -> None:
    repo = IndexRepository(memory_db)
    first = repo.upsert("a.md", "markdown", None, "fp1", [Chunk("para:1-1", "Réunion à Lyon")])
    assert first.version == 1
    same = repo.upsert("a.md", "markdown", None, "fp1", [Chunk("para:1-1", "Réunion à Lyon")])
    assert same.version == 1
    changed = repo.upsert("a.md", "markdown", None, "fp2", [Chunk("para:1-1", "Orion bench")])
    assert changed.version == 2
    assert repo.search("orion")[0].path_ref == "a.md"
    assert repo.search("Lyon") == []  # old chunks replaced


def test_search_ignores_accents_and_fts_syntax(memory_db: sqlite3.Connection) -> None:
    repo = IndexRepository(memory_db)
    repo.upsert("a.md", "markdown", None, "fp", [Chunk("para:1-1", "Réunion prévue")])
    assert len(repo.search("reunion PREVUE")) == 1
    assert repo.search('" OR * NEAR(') == []


def test_remove(memory_db: sqlite3.Connection) -> None:
    repo = IndexRepository(memory_db)
    repo.upsert("a.md", "markdown", None, "fp", [Chunk("para:1-1", "Orion")])
    assert repo.remove("a.md") and not repo.remove("a.md")
    assert repo.search("Orion") == [] and repo.known_paths() == set()


def test_search_any_word_and_source_version(memory_db: sqlite3.Connection) -> None:
    repo = IndexRepository(memory_db)
    repo.upsert("a.md", "markdown", None, "fp", [Chunk("para:1-1", "Orion bench")])
    assert repo.search("Orion Helios") == []
    [hit] = repo.search("Orion Helios", match_any=True)
    assert (hit.path_ref, hit.source_version) == ("a.md", 1)


def test_eval_journal_storage(memory_db: sqlite3.Connection) -> None:
    journal = EvalRepository(memory_db)
    assert journal.count() == 0
    journal.add("answer", "mock", "mock", "fictitious prompt", "pong", 3)
    [record] = journal.list()
    assert (record.task_kind, record.latency_ms, record.rating) == ("answer", 3, None)


def test_transactions_from_two_threads_wait_for_each_other(tmp_path: Path) -> None:
    # The app indexes in the background while the chat writes: one shared connection.
    conn = open_database(tmp_path / "shared.db")
    inside, release = threading.Event(), threading.Event()
    errors: list[Exception] = []

    def first() -> None:
        with transaction(conn):
            inside.set()
            release.wait(5)

    def second() -> None:
        inside.wait(5)
        try:
            with transaction(conn):
                pass
        except sqlite3.OperationalError as exc:  # "cannot start a transaction within…"
            errors.append(exc)

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    inside.wait(5)
    time.sleep(0.1)  # let the second thread try while the first is inside
    release.set()
    for thread in threads:
        thread.join(5)
    conn.close()
    assert errors == []
