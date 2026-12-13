"""Conversation window, headless (pytest-qt): Enter / Shift+Enter, replies, proposal cards,
appearance saved and restored (T-UI-01, T-CHAT-01, T-CHAT-04 through the UI)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.i18n import t
from tancrede.services.chat_commands import suggest
from tancrede.ui.appearance import (
    FILE_NAME,
    HOUSE_FONT,
    MONO_FONT,
    OPEN_MODE_RED,
    PRESET_FIELDS,
    PRESETS,
    Appearance,
    load_appearance,
    mix,
    stylesheet,
)
from tancrede.ui.appearance_dialog import AppearanceDialog, safe_font_name
from tancrede.ui.chat_view import Bubble, ChatView
from tancrede.ui.presenters import Theme
from tancrede.ui.shell import DesktopShell, app_font
from tests.helpers_app import open_app, write_config


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    context.index.refresh()
    yield context
    context.close()


@pytest.fixture
def shell(ctx: AppContext, qtbot: QtBot) -> Iterator[DesktopShell]:
    font = QApplication.font()
    window = DesktopShell(ctx)
    qtbot.addWidget(window)
    window.show()
    yield window
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setStyleSheet("")  # do not leak the theme into other tests
        app.setFont(font)


def _type(shell: DesktopShell, text: str) -> None:
    shell.chat.prompt.insertPlainText(text)


def test_opens_on_the_chat_with_the_daily_brief(shell: DesktopShell) -> None:
    assert shell.stack.currentWidget() is shell.chat
    transcript = shell.chat.transcript()
    assert t("ui.chat.welcome") in transcript
    assert "Point du jour" in transcript


def test_t_ui_01_enter_sends_shift_enter_adds_a_line(shell: DesktopShell) -> None:
    prompt = shell.chat.prompt
    QTest.keyClicks(prompt, "Bonjour")  # ASCII only: QTest types Latin-1 key codes
    QTest.keyClick(prompt, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(prompt, "Tancrede")
    assert prompt.toPlainText() == "Bonjour\nTancrede"
    QTest.keyClick(prompt, Qt.Key.Key_Return)
    assert prompt.toPlainText() == ""
    transcript = shell.chat.transcript()
    assert "user: <p>Bonjour<br>Tancrede</p>" in transcript
    assert "Que puis-je faire pour vous" in transcript  # local greeting, no model


def test_empty_message_is_not_sent(shell: DesktopShell) -> None:
    before = len(shell.chat.items)
    QTest.keyClick(shell.chat.prompt, Qt.Key.Key_Enter)
    assert len(shell.chat.items) == before


def test_user_text_is_escaped(shell: DesktopShell) -> None:
    _type(shell, "<b>gras</b>")
    shell.chat.send()
    assert "&lt;b&gt;gras&lt;/b&gt;" in shell.chat.transcript()


def test_question_runs_off_the_ui_thread_and_shows_sources(
    shell: DesktopShell, qtbot: QtBot
) -> None:
    _type(shell, "When is the Orion prototype review?")
    shell.chat.send()
    qtbot.waitUntil(lambda: not shell.chat.busy, timeout=5000)
    transcript = shell.chat.transcript()
    assert "2027-03-15" in transcript and "orion_kickoff.md" in transcript


def test_cancel_drops_the_result(shell: DesktopShell, qtbot: QtBot) -> None:
    _type(shell, "When is the Orion prototype review?")
    shell.chat.send()
    QTest.keyClick(shell.chat.prompt, Qt.Key.Key_Escape)
    assert not shell.chat.busy and shell.chat.send_button.isEnabled()
    qtbot.wait(200)
    assert "orion_kickoff.md" not in shell.chat.transcript()
    assert t("ui.conversation.cancelled") in shell.chat.transcript()


def test_note_capture_in_the_chat(shell: DesktopShell, ctx: AppContext) -> None:
    _type(shell, "Note : le banc est libre jeudi")
    shell.chat.send()
    [note] = ctx.notes.list()
    assert t("ui.chat.note_saved", id=note.id) in shell.chat.transcript()


def test_proposal_card_confirm_and_reject(shell: DesktopShell, ctx: AppContext) -> None:
    _type(shell, "Ajoute une tâche réserver le banc au projet Orion pour vendredi")
    shell.chat.send()
    [card] = shell.chat.cards()
    assert "Orion (nouveau projet)" in card.label.text()
    assert ctx.projects.projects() == []
    card.confirm()
    assert card.status.text() == t("ui.chat.applied")
    # Bug: the buttons stayed on a decided card and looked clickable.
    assert card.confirm_button.isHidden() and card.reject_button.isHidden()
    [project] = ctx.projects.projects()
    assert [task.title for task in ctx.projects.tasks(project.id)] == ["réserver le banc"]
    assert shell.projects.project_list.count() == 1  # other views refreshed

    _type(shell, "Crée un projet Helios")
    shell.chat.send()
    card = shell.chat.cards()[-1]
    card.reject()
    assert card.status.text() == t("ui.chat.rejected")
    assert [p.title for p in ctx.projects.projects()] == ["Orion"]


def test_stale_card_shows_the_replacement(shell: DesktopShell, ctx: AppContext) -> None:
    _type(shell, "Ajoute une tâche relire le plan au projet Orion")
    shell.chat.send()
    shell.chat.cards()[-1].confirm()
    [project] = ctx.projects.projects()
    _type(shell, "Ajoute une tâche réserver le banc au projet Orion")
    shell.chat.send()
    card = shell.chat.cards()[-1]
    # The project changes before confirmation (another task added and confirmed).
    _type(shell, "Ajoute une tâche appeler le labo au projet Orion")
    shell.chat.send()
    shell.chat.cards()[-1].confirm()
    card.confirm()
    assert card.status.text() == t("ui.chat.stale")
    replacement = shell.chat.cards()[-1]
    assert replacement is not card and replacement.confirm_button.isEnabled()
    replacement.confirm()
    titles = sorted(task.title for task in ctx.projects.tasks(project.id))
    assert titles == ["appeler le labo", "relire le plan", "réserver le banc"]


def test_menu_shortcuts_switch_views(shell: DesktopShell) -> None:
    QTest.keyClick(shell, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    assert shell.stack.currentWidget() is shell.projects
    QTest.keyClick(shell, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    assert shell.stack.currentWidget() is shell.chat


def test_t_ui_01_appearance_saved_and_restored(
    shell: DesktopShell, ctx: AppContext, qtbot: QtBot
) -> None:
    dark = PRESETS["dark"].model_copy(update={"font_size": 14})
    shell.set_appearance(dark)
    app = QApplication.instance()
    assert isinstance(app, QApplication) and dark.background in app.styleSheet()
    assert app.font().pointSize() == 14
    assert load_appearance(ctx.paths.root) == dark
    again = DesktopShell(ctx)
    qtbot.addWidget(again)
    assert again.appearance == dark


def test_appearance_dialog_previews_and_cancels(shell: DesktopShell, qtbot: QtBot) -> None:
    previews: list[Appearance] = []
    dialog = AppearanceDialog(Appearance(), previews.append)
    qtbot.addWidget(dialog)
    dialog.preset.setCurrentIndex(dialog.preset.findData("sepia"))
    dialog.set_colour("accent", "#123456")
    dialog.size_box.setValue(16)
    assert dialog.value.background == PRESETS["sepia"].background
    assert (dialog.value.accent, dialog.value.font_size) == ("#123456", 16)
    assert previews[-1] == dialog.value
    dialog.reject()
    assert previews[-1] == Appearance()  # cancel restores the initial look


def test_invalid_appearance_file_falls_back(tmp_path: Path) -> None:
    (tmp_path / FILE_NAME).write_text(
        json.dumps({"background": "red; } QWidget { image: url(x)", "font_size": 99}),
        encoding="utf-8",
    )
    assert load_appearance(tmp_path) == Appearance()
    (tmp_path / FILE_NAME).write_text("not json", encoding="utf-8")
    assert load_appearance(tmp_path) == Appearance()


def test_stylesheet_and_font_names_are_sanitised() -> None:
    assert safe_font_name('Bad"; } QWidget {') == "Bad  QWidget "
    appearance = Appearance(font_family="DejaVu Sans", font_size=12)
    assert "font" not in stylesheet(appearance)  # the font is the application font
    font = app_font(appearance, QFont())
    assert (font.family(), font.pointSize()) == ("DejaVu Sans", 12)


def test_open_mode_warning_stays_red_in_every_theme() -> None:
    for appearance in PRESETS.values():
        sheet = stylesheet(appearance)
        assert f'QLabel#modeIndicator[mode="open"] {{ background: {OPEN_MODE_RED};' in sheet


def test_preset_brings_back_the_house_font(shell: DesktopShell, qtbot: QtBot) -> None:
    dialog = AppearanceDialog(Appearance(font_family="DejaVu Sans"), lambda _value: None)
    qtbot.addWidget(dialog)
    dialog.preset.setCurrentIndex(dialog.preset.findData("linen"))
    assert dialog.value.font_family == HOUSE_FONT
    assert dialog.value.assistant_bubble == PRESETS["linen"].assistant_bubble


def test_assistant_bubble_outlined_only_when_it_is_a_card() -> None:
    assert "border: 1px solid" not in _assistant_rule(PRESETS["light"])
    assert "border: 1px solid" in _assistant_rule(PRESETS["linen"])


def test_saved_file_without_outline_gets_the_default(tmp_path: Path) -> None:
    (tmp_path / FILE_NAME).write_text(json.dumps({"background": "#202020"}), encoding="utf-8")
    loaded = load_appearance(tmp_path)
    assert (loaded.background, loaded.outline) == ("#202020", Appearance().outline)


def _assistant_rule(appearance: Appearance) -> str:
    sheet = stylesheet(appearance)
    start = sheet.index("QFrame#assistantBubble {")
    return sheet[start : sheet.index("}", start)]


def test_terminal_style_toggles_and_is_kept(
    shell: DesktopShell, ctx: AppContext, qtbot: QtBot
) -> None:
    shell.chat.add_bubble("user", "<p>Où en est Orion ?</p>")
    shell.terminal_action.trigger()
    assert shell.appearance.terminal and shell.chat.terminal
    bubble = shell.chat.items[-1]
    assert isinstance(bubble, Bubble)
    assert "vous ›" in shell.chat.transcript() and "tancrède ›" in shell.chat.transcript()
    app = QApplication.instance()
    assert isinstance(app, QApplication) and f'font-family: "{MONO_FONT}"' in app.styleSheet()
    assert load_appearance(ctx.paths.root).terminal
    again = DesktopShell(ctx)
    qtbot.addWidget(again)
    assert again.chat.terminal and again.terminal_action.isChecked()
    shell.terminal_action.trigger()
    assert not shell.chat.terminal and "vous ›" not in shell.chat.transcript()


def test_terminal_prefix_sits_on_the_first_line() -> None:
    bubble = Bubble("assistant", "<p>Bonjour</p>")
    bubble.set_style("<b>tancrède ›</b>", Theme())
    assert bubble.label.text() == "<p><b>tancrède ›</b> Bonjour</p>"
    bubble.set_html("<ul><li>un</li></ul>")
    assert bubble.label.text() == "<p><b>tancrède ›</b></p><ul><li>un</li></ul>"
    bubble.set_style("", Theme())
    assert bubble.label.text() == "<ul><li>un</li></ul>"


def test_headings_and_code_take_the_theme_colours(shell: DesktopShell) -> None:
    shell.set_appearance(PRESETS["linen"])
    bubble = shell.chat.add_bubble("assistant", "<h3>Titre</h3><p><code>/aide</code></p>")
    accent = PRESETS["linen"].accent
    assert f'<h3 style="color: {accent}' in bubble.label.text()
    assert f'<code style="color: {accent}; background-color: {PRESETS["linen"].outline};' in (
        bubble.label.text()
    )


def test_presets_keep_the_terminal_choice() -> None:
    assert "terminal" not in PRESET_FIELDS


def test_mix_moves_a_colour_towards_another() -> None:
    assert mix("#000000", "#ffffff", 0.5) == "#808080"
    assert mix("#3f6b5a", "#3f6b5a", 0.3) == "#3f6b5a"


def test_buttons_highlight_on_hover_in_both_styles() -> None:
    for terminal in (False, True):
        sheet = stylesheet(Appearance(terminal=terminal))
        assert "QPushButton:hover" in sheet and "QPushButton#secondary:hover" in sheet


def test_ctrl_l_clears_the_screen_and_time_option_is_kept(
    shell: DesktopShell, ctx: AppContext, qtbot: QtBot
) -> None:
    QTest.keyClick(shell, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    assert t("commands.cleared").split(".")[0] in shell.chat.transcript()
    assert len(shell.chat.items) == 1
    shell.timestamps_action.trigger()
    assert shell.chat.timestamps and load_appearance(ctx.paths.root).timestamps


def test_language_menu_saves_the_choice_for_the_next_start(
    shell: DesktopShell, ctx: AppContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []

    def record_information(parent: object, title: str, text: str) -> None:
        shown.append(text)

    monkeypatch.setattr("tancrede.ui.shell.QMessageBox.information", record_information)
    shell.language_actions["en"].trigger()
    assert load_appearance(ctx.paths.root).language == "en"
    assert shown == [t("ui.language.restart")]
    assert shell.language_actions["en"].isChecked()


def test_startup_notice_shown_after_the_brief(ctx: AppContext, qtbot: QtBot) -> None:
    view = ChatView(ctx.agent, ctx.projects, notices=("notices.outlook_not_installed",))
    qtbot.addWidget(view)
    last = view.transcript().splitlines()[-1]
    assert last.startswith("assistant:") and "outlook.enabled = false" in last


def test_quit_command_closes_the_window(shell: DesktopShell, qtbot: QtBot) -> None:
    assert any(entry.usage == "/quitter" for entry in suggest("/qu"))
    _type(shell, "/quitter")
    shell.chat.send()
    qtbot.waitUntil(lambda: not shell.isVisible(), timeout=2000)
