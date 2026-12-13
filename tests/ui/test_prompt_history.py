"""Up / Down walk the person's past messages, Ctrl+R searches them (W4-32), headless."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.i18n import t
from tancrede.ui.shell import DesktopShell
from tests.helpers_app import open_app, write_config

UP, DOWN = Qt.Key.Key_Up, Qt.Key.Key_Down


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    write_config(folder)
    return folder


@pytest.fixture
def ctx(home: Path) -> Iterator[AppContext]:
    context = open_app(home)
    yield context
    context.close()


def _shell(ctx: AppContext, qtbot: QtBot) -> DesktopShell:
    window = DesktopShell(ctx)
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()  # menu shortcuts and focus need the active window
    qtbot.waitUntil(window.isActiveWindow, timeout=2000)
    return window


def _send(shell: DesktopShell, qtbot: QtBot, text: str) -> None:
    shell.chat.prompt.setPlainText(text)
    shell.chat.send()
    qtbot.waitUntil(lambda: not shell.chat.busy, timeout=5000)  # a reply ends the turn


def _text(shell: DesktopShell) -> str:
    return shell.chat.prompt.toPlainText()


def test_up_and_down_recall_sent_messages_and_the_draft(ctx: AppContext, qtbot: QtBot) -> None:
    shell = _shell(ctx, qtbot)
    _send(shell, qtbot, "Ajoute une tâche réserver le banc au projet Orion")
    _send(shell, qtbot, "/matin")
    prompt = shell.chat.prompt
    prompt.setPlainText("brouillon")
    QTest.keyClick(prompt, UP)
    assert _text(shell) == "/matin" and not prompt.commands.isVisible()
    QTest.keyClick(prompt, UP)
    assert _text(shell).startswith("Ajoute une tâche")
    QTest.keyClick(prompt, DOWN)
    QTest.keyClick(prompt, DOWN)
    assert _text(shell) == "brouillon"
    QTest.keyClick(prompt, UP)
    QTest.keyClick(prompt, Qt.Key.Key_Escape)  # back to the draft, nothing cancelled
    assert _text(shell) == "brouillon"


def test_arrows_move_inside_a_long_message_first(ctx: AppContext, qtbot: QtBot) -> None:
    shell = _shell(ctx, qtbot)
    _send(shell, qtbot, "Bonjour")
    prompt = shell.chat.prompt
    prompt.recall("ligne 1\nligne 2")  # cursor at the end, on the second line
    QTest.keyClick(prompt, UP)
    assert _text(shell) == "ligne 1\nligne 2"  # the cursor moved up a line
    QTest.keyClick(prompt, UP)
    assert _text(shell) == "Bonjour"


def test_history_survives_a_restart_without_labelled_messages(home: Path, qtbot: QtBot) -> None:
    first = open_app(home)
    try:
        shell = _shell(first, qtbot)
        _send(shell, qtbot, "Quand est la revue du prototype Orion ?")
        _send(shell, qtbot, "Note : FICTIVE-SECRET budget")  # labelled: refused, never kept
        QTest.keyClick(shell.chat.prompt, UP)
        assert _text(shell) == "Quand est la revue du prototype Orion ?"
    finally:
        first.close()
    second = open_app(home)
    try:
        shell = _shell(second, qtbot)
        assert shell.chat.prompt.history.entries == ("Quand est la revue du prototype Orion ?",)
    finally:
        second.close()


def test_ctrl_r_searches_the_history(ctx: AppContext, qtbot: QtBot) -> None:
    shell = _shell(ctx, qtbot)
    for message in ("Revue Orion jeudi", "Bonjour", "Prépare la revue", "Merci"):
        _send(shell, qtbot, message)
    shell.chat.prompt.setPlainText("brouillon")
    QTest.keyClick(shell, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
    bar = shell.chat.search_bar
    assert bar.isVisible() and bar.edit.hasFocus()
    QTest.keyClicks(bar.edit, "revue")
    assert _text(shell) == "Prépare la revue"  # newest match, accents ignored
    QTest.keyClick(bar.edit, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
    assert _text(shell) == "Revue Orion jeudi"
    QTest.keyClick(bar.edit, DOWN)
    assert _text(shell) == "Prépare la revue"
    QTest.keyClick(bar.edit, Qt.Key.Key_Return)  # taken into the prompt, not sent
    assert not bar.isVisible() and _text(shell) == "Prépare la revue"
    assert shell.chat.prompt.hasFocus()

    QTest.keyClick(shell, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(bar.edit, "introuvable")
    assert bar.status.text() == t("ui.chat.search_none")
    QTest.keyClick(bar.edit, Qt.Key.Key_Escape)
    assert not bar.isVisible() and _text(shell) == "Prépare la revue"  # the draft back
