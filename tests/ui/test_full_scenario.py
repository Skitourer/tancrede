"""T-E2E-01, the W4 gate: the full scenario of a new user, end to end.

A fresh `real` data directory under tmp (fictitious data only), `config init` against a
local OpenAI-compatible server, `index` and `search` from the command line, then the
desktop app for a working session, a restart and a model outage. The server is scripted
and records every request, so the test also checks what actually left the app.
"""

from __future__ import annotations

import html
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.app.cli import build_parser, main
from tancrede.app.config_commands import run_config
from tancrede.app.destinations import refuse_open
from tancrede.config.profiles import Profile
from tancrede.i18n import t
from tancrede.ui.shell import DesktopShell
from tests.conftest import SYNTHETIC
from tests.helpers_agent import say
from tests.helpers_app import open_app
from tests.integration.test_config_command import ScriptedConsole

LABEL = "FICTIVE-SECRET"
NEW_MESSAGE = "New message from the person:\n<<<\n"
TASK_TITLE = "Réserver le banc d'essai"
NOTE_TEXT = "Le banc d'essai est libre jeudi matin."


def _evidence_id(prompt: str, file_name: str) -> str | None:
    """Marker of the search result naming this file, e.g. `E2`, if the app sent one."""
    for line in prompt.splitlines():
        if line.startswith("[E") and file_name in line:
            return line[1 : line.index("]")]
    return None


def _agent_answer(prompt: str, due: str) -> str:
    """What the scripted model answers to one agent step."""
    message = prompt.partition(NEW_MESSAGE)[2].partition("\n>>>")[0]
    if "revue du prototype Orion" in message:
        evidence = _evidence_id(prompt, "orion_kickoff.md")
        if evidence is None:
            return say("", ("search_sources", {"query": "Orion prototype review"}))
        return say(f"La revue du prototype Orion est prévue le 15 mars 2027 [{evidence}].")
    if "réserver le banc" in message:
        args: dict[str, object] = {"title": TASK_TITLE, "project": "Orion", "due": due}
        return say("Je te propose cette tâche.", ("propose_task", args))
    if "Retiens" in message:
        return say("Je garde cette note.", ("propose_note", {"text": NOTE_TEXT}))
    return say("Bonjour ! Que puis-je faire pour toi ?")


@dataclass
class ModelServer:
    """A local OpenAI-compatible server: lists models, answers chat completions
    (streamed or not) from `_agent_answer`, and records every request body."""

    due: str
    requests: list[str] = field(default_factory=list[str])
    server: HTTPServer | None = None

    @property
    def url(self) -> str:
        assert self.server is not None
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def start(self) -> None:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                self._send("application/json", json.dumps({"data": [{"id": "fictive"}]}))

            def do_POST(self) -> None:  # noqa: N802
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
                owner.requests.append(raw)
                body = json.loads(raw)
                prompt = body["messages"][-1]["content"]
                text = _agent_answer(prompt, owner.due)
                if body.get("stream"):
                    event = {"model": "fictive", "choices": [{"delta": {"content": text}}]}
                    stream = f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n"
                    self._send("text/event-stream", stream)
                else:
                    message = {"message": {"content": text}}
                    self._send("application/json", json.dumps({"choices": [message]}))

            def _send(self, content_type: str, text: str) -> None:
                data = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    @property
    def sent(self) -> str:
        return "\n".join(self.requests)


@pytest.fixture
def model() -> Iterator[ModelServer]:
    server = ModelServer(due=(date.today() + timedelta(days=2)).isoformat())
    server.start()
    yield server
    server.stop()


def _cli(env: dict[str, str], *args: str) -> int:
    return main(["--profile", "real", *args], environ=env)


def _shell(ctx: AppContext, qtbot: QtBot) -> DesktopShell:
    window = DesktopShell(ctx)
    qtbot.addWidget(window)
    window.show()
    return window


def _send(shell: DesktopShell, qtbot: QtBot, text: str) -> None:
    shell.chat.prompt.insertPlainText(text)
    shell.chat.send()
    qtbot.waitUntil(lambda: not shell.chat.busy, timeout=10000)


def test_t_e2e_01_full_scenario(
    clean_env: dict[str, str],
    model: ModelServer,
    qtbot: QtBot,
    capsys: pytest.CaptureFixture[str],
) -> None:
    home = Path(clean_env["TANCREDE_HOME"])
    documents = (SYNTHETIC / "documents").as_posix()

    # 1. Install: `config init` (enclave, one folder, the local model, one excluded label),
    #    which also tests the model.
    console = ScriptedConsole(["", documents, "", model.url, "", LABEL, "non"])
    init = build_parser().parse_args(["config", "init"])
    status = run_config(
        init,
        Profile.REAL,
        clean_env,
        console,
        refuse_open,
        tame_finder=lambda: None,
        outlook_finder=lambda: False,
    )
    assert status == 0, console.output
    assert console.unused == []
    assert len(model.requests) == 1

    # 2. Index and search from the command line, without model.
    assert _cli(clean_env, "index") == 0
    assert _cli(clean_env, "search", "Orion prototype review") == 0
    out = capsys.readouterr().out
    assert "orion_kickoff.md" in out
    assert "label_body.md" not in out  # T-CLS-01: labelled documents are not indexed
    assert len(model.requests) == 1

    # 3. First session in the desktop app.
    ctx = open_app(home)
    shell = _shell(ctx, qtbot)
    assert shell.mode_indicator.text() == t("mode.indicator_enclave")
    assert t("ui.chat.welcome") in shell.chat.transcript()

    _send(shell, qtbot, "Bonjour")
    assert "Que puis-je faire pour toi" in shell.chat.transcript()

    # Sourced answer: the model searches, then cites the excerpt the app retrieved.
    _send(shell, qtbot, "Quand est la revue du prototype Orion ?")
    transcript = shell.chat.transcript()
    assert "15 mars 2027" in transcript and "orion_kickoff.md" in transcript

    # A message carrying the excluded label never reaches the model (T-CHAT-03).
    before = len(model.requests)
    _send(shell, qtbot, f"{LABEL} budget Helios")
    assert len(model.requests) == before
    assert html.escape(t("assistant.refused")) in shell.chat.transcript()

    # Writes are cards: nothing changes before confirmation (T-AGENT-01).
    _send(shell, qtbot, "Il faut réserver le banc pour Orion")
    [task_card] = shell.chat.cards()
    assert ctx.projects.projects() == []
    task_card.confirm()
    [project] = ctx.projects.projects()
    [task] = ctx.projects.tasks(project.id)
    assert (project.title, task.title, task.due) == ("Orion", TASK_TITLE, model.due)

    _send(shell, qtbot, "Retiens que le banc est libre jeudi")
    note_card = shell.chat.cards()[-1]
    assert ctx.notes.list() == []
    note_card.confirm()
    [note] = ctx.notes.list()

    # The note is edited in the notes view: a new version, the original kept (T-NOTE-01).
    shell.notes.refresh()
    shell.notes.note_list.setCurrentRow(0)
    shell.notes.editor.setPlainText(NOTE_TEXT + " Réservé pour Orion.")
    shell.notes.save()
    assert shell.notes.history.count() == 2
    shell.notes.search.setText("banc Orion")
    assert shell.notes.note_list.count() == 1

    # The morning plan, by command and without model, lists the new task.
    before = len(model.requests)
    _send(shell, qtbot, "/matin")
    morning = shell.chat.transcript().split("/matin")[-1]
    assert html.escape(TASK_TITLE) in morning
    assert len(model.requests) == before
    ctx.close()

    # 4. Restart: conversation, task and note are still there.
    ctx = open_app(home)
    try:
        shell = _shell(ctx, qtbot)
        assert "Quand est la revue du prototype Orion" in shell.chat.transcript()
        assert [n.id for n in ctx.notes.list()] == [note.id]
        assert [t.title for p in ctx.projects.projects() for t in ctx.projects.tasks(p.id)] == [
            TASK_TITLE
        ]

        # 5. The model goes down: visible simple mode, local search still answers (T-OFF-01).
        model.stop()
        _send(shell, qtbot, "When is the Orion prototype review?")
        outage = shell.chat.transcript().split("When is the Orion prototype review?")[-1]
        assert html.escape(t("agent.model_failed")) in outage
        assert "orion_kickoff.md" in outage
    finally:
        ctx.close()

    # 6. What left the app: never a labelled document nor the injected address (§5, §17).
    assert "2027-03-15" in model.sent  # the check reads the real traffic
    assert "orion_kickoff.md" in model.sent and "synthetic" not in model.sent  # no folders
    for secret in (LABEL, "attacker@example.invalid"):
        assert secret not in model.sent

    # 7. `real` logs after the full scenario and a forced error carry no text (T-DEV-03).
    logs = "\n".join(p.read_text(encoding="utf-8") for p in (home / "logs").glob("*.log*"))
    assert logs
    for text in ("Orion", "banc", "revue", "Helios", "2027"):
        assert text not in logs
