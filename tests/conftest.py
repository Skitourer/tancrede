from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from tancrede.persistence.database import open_database

# Headless Qt for UI tests (pytest-qt), locally and in CI.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parents[1]
SYNTHETIC = REPO / "fixtures" / "synthetic"


@pytest.fixture
def repo() -> Path:
    return REPO


@pytest.fixture
def clean_env(tmp_path: Path) -> dict[str, str]:
    """An environment without any coding-assistant marker, real data under tmp."""
    return {"TANCREDE_HOME": str(tmp_path / "TancredeHome")}


@pytest.fixture
def memory_db() -> Iterator[sqlite3.Connection]:
    """A migrated in-memory database, closed after the test."""
    conn = open_database(":memory:")
    yield conn
    conn.close()
