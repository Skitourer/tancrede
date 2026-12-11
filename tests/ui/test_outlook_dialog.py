"""Settings › Outlook dialog and its menu entry."""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.i18n import t
from tancrede.ui.outlook_dialog import OutlookDialog
from tancrede.ui.shell import DesktopShell
from tests.helpers_app import open_app, write_config


@pytest.fixture
def home(tmp_path: Path) -> Path:
    path = tmp_path / "home"
    write_config(path)
    return path


@pytest.fixture
def ctx(home: Path) -> Iterator[AppContext]:
    context = open_app(home)
    yield context
    context.close()


def test_dialog_ticks_actions_and_checks_domains(qtbot: QtBot) -> None:
    dialog = OutlookDialog(["draft"], ["orion.example"])
    qtbot.addWidget(dialog)
    assert dialog.chosen_actions == ["draft"]
    assert dialog.domains_edit.text() == "orion.example"
    dialog.checks["send"].setChecked(True)
    dialog.checks["draft"].setChecked(False)
    dialog.domains_edit.setText("orion example")
    dialog.accept()
    assert dialog.result() != OutlookDialog.DialogCode.Accepted  # stays open on a typo
    assert "« orion »" in dialog.error.text()
    dialog.domains_edit.setText("@Helios.example")
    dialog.accept()
    assert dialog.chosen_actions == ["send"] and dialog.domains == ["helios.example"]


def test_menu_needs_outlook_connected(ctx: AppContext, qtbot: QtBot) -> None:
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    assert shell.outlook_action.text() == t("ui.menu.outlook")
    assert not shell.outlook_action.isEnabled()  # Outlook is off in this configuration


def test_saving_writes_the_config_and_asks_for_a_restart(
    ctx: AppContext, home: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[str] = []

    def inform(_parent: object, _title: str, text: str) -> None:
        told.append(text)

    monkeypatch.setattr(QMessageBox, "information", inform)
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    assert shell.save_outlook(["respond"], ["orion.example"])
    data = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    assert data["outlook"]["actions"] == ["respond"]
    assert told == [t("ui.outlook.restart")]
