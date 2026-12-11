"""Help menu: guide, chat commands, shortcuts, logs, bug report, About (maintainer ask)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMessageBox, QPushButton
from pytestqt.qtbot import QtBot

from tancrede import __version__
from tancrede.app.bootstrap import AppContext
from tancrede.app.destinations import Destination
from tancrede.i18n import t
from tancrede.ui import help as help_module
from tancrede.ui.help import TextDialog, about_lines, guide_url, lines_html
from tancrede.ui.privacy import privacy_lines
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


def test_privacy_explains_the_modes_and_shows_this_installation(
    ctx: AppContext, shell: DesktopShell, shown: list[TextDialog], opened: list[QUrl]
) -> None:
    shell.help_actions["privacy"].trigger()
    dialog = shown[0]
    text = "\n".join(dialog.lines)
    for part in ("Mode enclave (par défaut) :", "Mode ouvert :", "Pseudonymes :", "[email-3]"):
        assert part in text
    assert t("ui.privacy.mode_enclave") in text and t("ui.privacy.outlook_off") in text
    labels = len(ctx.settings.classification.excluded_labels)
    assert labels > 0 and t("ui.privacy.labels", count=labels) in text
    guide = next(
        b for b in dialog.findChildren(QPushButton) if b.text() == t("ui.help.privacy_guide")
    )
    guide.click()
    assert opened[-1].toString() == "https://skitourer.github.io/tancrede/fr/guide/privacy/"


def test_mode_panel_leads_to_the_privacy_help(shell: DesktopShell, shown: list[TextDialog]) -> None:
    shell.mode_indicator.show_details()
    shell.mode_indicator.panel.label.linkActivated.emit("privacy")
    assert not shell.mode_indicator.panel.isVisible()
    assert shown and shown[0].windowTitle() == t("ui.help.privacy")


def test_privacy_lines_follow_the_settings() -> None:
    open_lines = privacy_lines(
        mode="open",
        overridden=False,
        destinations=(Destination("gpt-x", "api.example.com"),),
        excluded_labels=2,
        outlook=True,
        skip_private=False,
    )
    assert t("ui.privacy.mode_open") in "\n".join(open_lines)
    destination = t("mode.destination", model="gpt-x", address="api.example.com")
    assert "    " + destination in open_lines
    assert "  • " + t("ui.privacy.outlook_private_read") in open_lines
    overridden = privacy_lines(
        mode="enclave",
        overridden=True,
        destinations=(),
        excluded_labels=0,
        outlook=False,
        skip_private=True,
    )
    assert "  • " + t("ui.privacy.mode_overridden") in overridden
