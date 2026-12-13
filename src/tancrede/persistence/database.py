"""SQLite connection and versioned migrations (`PRAGMA user_version`)."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS: tuple[str, ...] = (
    # 1 — indexed sources and full-text chunks. Excluded content is never stored.
    """
    CREATE TABLE sources (
        id INTEGER PRIMARY KEY,
        path_ref TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        label TEXT,
        fingerprint TEXT NOT NULL,
        version INTEGER NOT NULL DEFAULT 1,
        indexed_at TEXT NOT NULL
    );
    CREATE VIRTUAL TABLE chunks USING fts5(
        text,
        source_id UNINDEXED,
        locator UNINDEXED,
        tokenize = 'unicode61 remove_diacritics 2'
    );
    """,
    # 2 — evaluation journal (SPEC §10): off by default, never in logs.
    """
    CREATE TABLE eval_records (
        id INTEGER PRIMARY KEY,
        task_kind TEXT NOT NULL,
        gateway TEXT NOT NULL,
        model TEXT NOT NULL,
        prompt TEXT NOT NULL,
        response TEXT NOT NULL,
        latency_ms INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        rating INTEGER CHECK (rating BETWEEN 1 AND 5)
    );
    """,
    # 3 — notes, project memory, proposals and mode changes (SPEC §6 data, W3).
    """
    CREATE TABLE notes (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        version INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE note_revisions (
        id INTEGER PRIMARY KEY,
        note_id INTEGER NOT NULL REFERENCES notes(id),
        version INTEGER NOT NULL,
        snapshot TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (note_id, version)
    );
    CREATE TABLE projects (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        status TEXT NOT NULL,
        version INTEGER NOT NULL
    );
    CREATE TABLE tasks (
        id INTEGER PRIMARY KEY,
        project_id INTEGER NOT NULL REFERENCES projects(id),
        title TEXT NOT NULL,
        status TEXT NOT NULL,
        due TEXT,
        version INTEGER NOT NULL,
        provenance TEXT NOT NULL
    );
    CREATE TABLE proposals (
        id INTEGER PRIMARY KEY,
        target TEXT NOT NULL,
        target_version INTEGER NOT NULL,
        action TEXT NOT NULL,
        state TEXT NOT NULL,
        created_at TEXT NOT NULL,
        replaced_by INTEGER REFERENCES proposals(id)
    );
    CREATE TABLE mode_changes (
        id INTEGER PRIMARY KEY,
        from_mode TEXT,
        to_mode TEXT NOT NULL,
        confirmed_at TEXT NOT NULL
    );
    """,
    # 4 — W3c: personality versions (SPEC §15) and kept conversations (SPEC §2 item 13).
    """
    CREATE TABLE personality_versions (
        id INTEGER PRIMARY KEY,
        profile TEXT NOT NULL,
        source TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE conversations (
        id INTEGER PRIMARY KEY,
        started_at TEXT NOT NULL
    );
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY,
        conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    """,
    # 5 — W3e: stable integer ids for TAME tasks and projects, project status (SPEC §16).
    """
    CREATE TABLE tame_links (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('task', 'project')),
        key TEXT NOT NULL,
        status TEXT,
        stamp INTEGER NOT NULL DEFAULT 0,
        UNIQUE (kind, key)
    );
    """,
    # 6 — W3: `/effacer` hides the messages on screen without ending the conversation.
    """
    ALTER TABLE conversations ADD COLUMN cleared_after INTEGER NOT NULL DEFAULT 0;
    """,
    # 7 — W3: pseudonyms of email addresses and names sent to models (SPEC §5).
    """
    CREATE TABLE pseudonyms (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('email', 'person')),
        key TEXT NOT NULL,
        value TEXT NOT NULL,
        UNIQUE (kind, key)
    );
    """,
    # 8 — W3d: last change of a task (stuck tasks, reviews) and rituals already shown.
    """
    ALTER TABLE tasks ADD COLUMN changed_on TEXT;
    CREATE TABLE ritual_runs (
        kind TEXT PRIMARY KEY,
        shown_on TEXT NOT NULL
    );
    """,
    # 9 — W3d: optional energy check-in, one per day, kept locally (T-ENERGY-01).
    """
    CREATE TABLE energy_checkins (
        day TEXT PRIMARY KEY,
        level TEXT NOT NULL CHECK (level IN ('low', 'normal', 'high'))
    );
    """,
    # 10 — W3d: facts the person asked to remember (T-MEM-01), conversation summaries
    # (T-SUMM-01): the summary covers the messages up to `summary_upto`.
    """
    CREATE TABLE memory_facts (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    ALTER TABLE conversations ADD COLUMN summary TEXT NOT NULL DEFAULT '';
    ALTER TABLE conversations ADD COLUMN summary_upto INTEGER NOT NULL DEFAULT 0;
    """,
    # 11 — consent to style learning (T-STYLE-01); no row means no consent.
    """
    CREATE TABLE style_consent (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        granted INTEGER NOT NULL,
        changed_at TEXT NOT NULL
    );
    """,
    # 12 — short id → Outlook EntryID of the indexed emails, so a confirmed action finds
    # its email (issue #37); filled by the index, excluded emails never listed.
    """
    CREATE TABLE mail_items (
        digest TEXT PRIMARY KEY,
        entry_id TEXT NOT NULL,
        reference TEXT NOT NULL
    );
    """,
    # 13 — drafts saved by a confirmed card, by content hash → EntryID, so that sending
    # the same mail sends that draft (W4-30).
    """
    CREATE TABLE saved_drafts (
        fingerprint TEXT PRIMARY KEY,
        entry_id TEXT NOT NULL
    );
    """,
)


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> None:
    current = schema_version(conn)
    for number, script in enumerate(MIGRATIONS[current:], start=current + 1):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")


# One transaction at a time per process: the UI thread, the agent and the background
# indexing share one connection, and a second BEGIN on it fails.
_transaction_lock = threading.RLock()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Generator[sqlite3.Connection]:
    with _transaction_lock:
        conn.execute("BEGIN")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")


def open_database(path: Path | str) -> sqlite3.Connection:
    # Autocommit mode; writes are grouped with `transaction()`.
    # Shared with the UI worker thread; sqlite3 is built serialized (threadsafety 3).
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    migrate(conn)
    return conn


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
