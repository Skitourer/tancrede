from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from tancrede import i18n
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


class _FakeOpenAI(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(length))
        assert self.path == "/v1/chat/completions"
        payload = {"model": body["model"], "choices": [{"message": {"content": "pong"}}]}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        assert self.path == "/v1/models"
        data = json.dumps({"data": [{"id": "tiny"}, {"id": "base"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def fake_server() -> Iterator[str]:
    """A local OpenAI-compatible server answering "pong" and listing two models."""
    server = HTTPServer(("127.0.0.1", 0), _FakeOpenAI)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def french_by_default(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests run in French whatever the machine's language; a test may switch to English."""

    def french(environ: Mapping[str, str] = os.environ) -> str:
        return "fr_FR"

    monkeypatch.setattr(i18n, "system_locale", french)
    i18n.set_locale("fr")
    yield
    i18n.set_locale("fr")
