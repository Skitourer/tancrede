"""The chat window with the agent, headless: background turn, cards, commands, memory."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.i18n import t
from tancrede.ui import chat_view
from tancrede.ui.chat_view import Bubble, ChatView
from tancrede.ui.presenters import Theme
from tests.helpers_agent import ScriptedGateway, build_agent, say
from tests.helpers_app import open_app, write_config


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    context.index.refresh()
    yield context
    context.close()


def _chat(ctx: AppContext, qtbot: QtBot, *script: str) -> ChatView:
    view = ChatView(build_agent(ctx, ScriptedGateway(list(script))), ctx.projects)
    qtbot.addWidget(view)
    view.show()
    return view


def _send(view: ChatView, text: str) -> None:
    view.prompt.insertPlainText(text)
    view.send()


def test_agent_turn_runs_in_background_and_shows_cards(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(
        ctx,
        qtbot,
        say("", ("list_projects", {})),
        say("Je propose **un projet**.", ("propose_project", {"title": "Helios"})),
    )
    _send(view, "Crée-moi un projet Helios")
    assert view.busy
    qtbot.waitUntil(lambda: not view.busy, timeout=5000)
    assert "<b>un projet</b>" in view.transcript()
    [card] = view.cards()
    assert "Helios" in card.label.text() and ctx.projects.projects() == []
    card.confirm()
    assert [p.title for p in ctx.projects.projects()] == ["Helios"]


def test_running_turn_shows_typing_dots_once(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot, say("Voici."))
    _send(view, "Bonjour")
    assert view.busy
    typing = [item for item in view.items if isinstance(item, Bubble) and item.typing]
    assert len(typing) == 1 and typing[0].label.toolTip() == t("ui.chat.thinking")
    first = typing[0].label.text()
    qtbot.waitUntil(lambda: typing[0].label.text() != first, timeout=2000)  # dots move
    assert not [label for label in view.findChildren(QLabel) if "Échap" in label.text()]
    qtbot.waitUntil(lambda: not view.busy, timeout=5000)
    assert not typing[0].typing and "Voici." in typing[0].label.text()


def test_cancel_during_the_agent_turn(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot, say("Voici.", ("propose_project", {"title": "Helios"})))
    _send(view, "Crée-moi un projet Helios")
    QTest.keyClick(view.prompt, Qt.Key.Key_Escape)
    qtbot.wait(200)
    assert view.cards() == [] and ctx.proposals.pending() == []
    assert t("ui.conversation.cancelled") in view.transcript()


def test_personality_commands_in_the_chat(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot)
    _send(view, "/perso humour 2")
    assert not view.busy  # local command, no model
    assert "2/5" in view.transcript()
    _send(view, "/perso couleur rouge")
    assert "Dimension inconnue" in view.transcript()


def test_conversation_is_restored_then_cleared(ctx: AppContext, qtbot: QtBot) -> None:
    first = _chat(ctx, qtbot, say("Bonjour Camille."))
    _send(first, "Je m'appelle Camille")
    qtbot.waitUntil(lambda: not first.busy, timeout=5000)
    again = _chat(ctx, qtbot)
    assert t("ui.chat.restored") in again.transcript()
    assert "Bonjour Camille." in again.transcript()
    again.submit("/nouvelle")
    assert "Camille" not in again.transcript()
    assert "Nouvelle conversation" in again.transcript()


def test_forget_card_clears_the_thread(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot, say("Bonjour."))
    _send(view, "Salut")
    qtbot.waitUntil(lambda: not view.busy, timeout=5000)
    _send(view, "/oublier")
    [card] = view.cards()
    card.confirm()
    assert "Salut" not in view.transcript()
    assert t("commands.forgotten") in view.transcript()


def test_thread_follows_the_last_message(ctx: AppContext, qtbot: QtBot) -> None:
    long_answer = "\n".join(f"- point {n}" for n in range(40))
    view = _chat(ctx, qtbot, *[say(long_answer)] * 3)
    view.resize(500, 400)
    bar = view.scroll_area.verticalScrollBar()
    for _ in range(2):
        _send(view, "Encore")
        qtbot.waitUntil(lambda: not view.busy, timeout=5000)
        qtbot.waitUntil(lambda: bar.maximum() > 0 and bar.value() == bar.maximum(), timeout=2000)
    bar.setValue(0)  # the person scrolls up to reread: the view stays there
    view.add_bubble("assistant", "<p>info</p>")
    qtbot.wait(50)
    assert bar.value() == 0
    _send(view, "Et maintenant ?")  # sending brings the end back
    qtbot.waitUntil(lambda: not view.busy, timeout=5000)
    qtbot.waitUntil(lambda: bar.value() == bar.maximum(), timeout=2000)


def test_typing_a_slash_proposes_commands_and_tab_completes(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot)
    commands = view.prompt.commands
    QTest.keyClicks(view.prompt, "/perso hu")
    assert commands.isVisible() and commands.count() == 1
    QTest.keyClick(view.prompt, Qt.Key.Key_Tab)
    assert view.prompt.toPlainText() == "/perso humour "
    QTest.keyClick(view.prompt, Qt.Key.Key_Down)  # 0 then 1
    QTest.keyClick(view.prompt, Qt.Key.Key_Return)  # completes, does not send
    assert view.prompt.toPlainText() == "/perso humour 1" and not commands.isVisible()
    QTest.keyClick(view.prompt, Qt.Key.Key_Return)  # now sends
    assert view.prompt.toPlainText() == "" and "Humour" in view.transcript()


def test_escape_closes_the_command_list_first(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot)
    QTest.keyClicks(view.prompt, "/")
    assert view.prompt.commands.isVisible()
    QTest.keyClick(view.prompt, Qt.Key.Key_Escape)
    assert not view.prompt.commands.isVisible() and view.prompt.toPlainText() == "/"


def test_old_items_leave_the_screen_with_a_note(
    ctx: AppContext, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat_view, "MAX_THREAD_ITEMS", 5)
    view = _chat(ctx, qtbot)
    for number in range(8):
        view.add_bubble("user", f"<p>message {number}</p>")
    assert len(view.items) == 5 and view.trimmed_note.isVisible()
    assert "message 7" in view.transcript() and "message 2" not in view.transcript()
    assert view.thread_layout.count() == chat_view.FIRST_ROW + 5
    view.clear_thread()
    assert not view.trimmed_note.isVisible() and view.thread_layout.count() == chat_view.FIRST_ROW


def test_message_times_shown_on_request(ctx: AppContext, qtbot: QtBot) -> None:
    view = _chat(ctx, qtbot)
    old = datetime(2026, 12, 1, 9, 5).astimezone()
    bubble = view.add_bubble("user", "<p>ancien</p>", old)
    assert "09:05" not in bubble.label.text()
    view.set_style(terminal=False, theme=Theme(), timestamps=True)
    assert "01/12/2026 09:05" in bubble.label.text()
    view.set_style(terminal=True, theme=Theme(), timestamps=True)
    assert "01/12/2026 09:05</span> <b>vous ›</b>" in bubble.label.text()
