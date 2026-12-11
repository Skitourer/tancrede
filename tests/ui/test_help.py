"""Help menu: guide, chat commands, shortcuts, logs, bug report, About (maintainer ask)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from tancrede import __version__
from tancrede.app.bootstrap import AppContext
from tancrede.i18n import t
from tancrede.ui import help as help_module
from tancrede.ui.help import TextDialog, about_lines, guide_url, lines_html
from tancrede.ui.shell import DesktopShell
from tests.helpers_app import open_app, write_config


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    yield context
    context.close()


@pytest.fixture
def opened() -> list[QUrl]:
    return []


@pytest.fixture
def shell(ctx: AppContext, qtbot: QtBot, opened: list[QUrl]) -> DesktopShell:
    window = DesktopShell(ctx, open_url=opened.append)
    qtbot.addWidget(window)
    return window


@pytest.fixture
def shown(monkeypatch: pytest.MonkeyPatch) -> list[TextDialog]:
    dialogs: list[TextDialog] = []

    def record(dialog: TextDialog) -> int:
        dialogs.append(dialog)
        return 0

    monkeypatch.setattr(TextDialog, "exec", record)
    return dialogs


def test_guide_opens_in_the_interface_language(shell: DesktopShell, opened: list[QUrl]) -> None:
    shell.help_actions["guide"].trigger()
    assert opened[0].toString() == "https://skitourer.github.io/tancrede/fr/"  # tests run in fr
    assert guide_url("en") == "https://skitourer.github.io/tancrede/"


def test_about_shows_versions_and_credits(shell: DesktopShell, shown: list[TextDialog]) -> None:
    shell.help_actions["about"].trigger()
    text = "\n".join(shown[0].lines)
    assert f"Tancrède {__version__}" in text and "Python" in text  # `tancrede version`
    assert "MIT" in text and "Inter" in text and "httpx" in text  # `tancrede credits`
    assert text.count(f"Tancrède {__version__}") == 1
    shown[0].copy()
    assert QGuiApplication.clipboard().text() == "\n".join(about_lines())


def test_shortcuts_list_the_menu_shortcuts(shell: DesktopShell, shown: list[TextDialog]) -> None:
    shell.help_actions["shortcuts"].trigger()
    text = "\n".join(shown[0].lines)
    assert f"Ctrl+1 — {t('ui.nav_conversation')}" in text
    assert f"— {t('ui.help.guide')}" in text  # F1 on most systems


def test_report_copies_versions_and_opens_a_new_issue(
    shell: DesktopShell, opened: list[QUrl], monkeypatch: pytest.MonkeyPatch
) -> None:
    def acknowledge(*_args: object) -> QMessageBox.StandardButton:
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "information", acknowledge)
    shell.help_actions["report"].trigger()
    assert QGuiApplication.clipboard().text() == help_module.version_text()
    assert opened[-1].toString() == "https://github.com/Skitourer/tancrede/issues/new"


def test_logs_folder_opens_even_before_any_log(
    shell: DesktopShell, ctx: AppContext, opened: list[QUrl]
) -> None:
    shell.help_actions["logs"].trigger()
    assert Path(opened[-1].toLocalFile()) == ctx.paths.logs_dir and ctx.paths.logs_dir.is_dir()


def test_chat_commands_entry_runs_the_help_command(shell: DesktopShell) -> None:
    before = shell.chat.transcript()
    shell.help_actions["commands"].trigger()
    assert "sois plus bref" in shell.chat.transcript() and "sois plus bref" not in before


def test_lines_html_escapes_and_bolds_headings() -> None:
    html = lines_html(["Tancrède 1.0", "Fonts:", "  <Inter>"])
    assert html == "<b>Tancrède 1.0</b><br><b>Fonts:</b><br>&nbsp;&nbsp;&nbsp;&nbsp;&lt;Inter&gt;"
