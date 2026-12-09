"""Blocking mode questions in the UI and the terminal (T-MODE-05/06)."""

from __future__ import annotations

import io

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox
from pytestqt.qtbot import QtBot

from tancrede.app import cli
from tancrede.config.profiles import Profile
from tancrede.policy.mode_switch import ModePrompt
from tancrede.ui import app as ui_app

DESTINATIONS = "• modèle « example-model » à l'adresse https://models.example.test/v1"


def test_dialog_defaults_to_no(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []

    def fake_warning(*args: object) -> QMessageBox.StandardButton:
        seen.extend((args[2], args[-1]))  # text, default button
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "warning", fake_warning)
    assert not ui_app.confirm_in_dialog(ModePrompt.SWITCH_TO_OPEN, DESTINATIONS)
    assert seen[1] == QMessageBox.StandardButton.No
    assert DESTINATIONS in str(seen[0])  # the warning names the model and its address

    def fake_yes(*args: object) -> QMessageBox.StandardButton:
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "warning", fake_yes)
    assert ui_app.confirm_in_dialog(ModePrompt.FIRST_LAUNCH_OPEN, DESTINATIONS)


def test_refused_startup_is_reported(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []

    def fake_critical(_parent: object, _title: str, text: str) -> None:
        shown.append(text)

    monkeypatch.setattr(QMessageBox, "critical", fake_critical)
    # REAL from a coding-assistant terminal is refused before anything is read (T-DEV-02).
    monkeypatch.setenv("CLAUDECODE", "1")
    assert QApplication.instance() is not None
    assert ui_app.run_ui(Profile.REAL) == 2
    assert len(shown) == 1


def test_terminal_refuses_when_nobody_can_answer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert not cli.confirm_in_terminal(ModePrompt.SWITCH_TO_OPEN, "")
    assert "refusé" in capsys.readouterr().out


def test_terminal_accepts_typed_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    class Tty(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdin", Tty("oui\n"))
    assert cli.confirm_in_terminal(ModePrompt.FIRST_LAUNCH_OPEN, DESTINATIONS)
