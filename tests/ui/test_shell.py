"""Desktop UI, headless (pytest-qt): navigation, mode indicator, conversation, notes,
projects and proposals (T-MODE-05, T-NOTE-01, T-ACT-01 through the UI)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.domain.proposals import Action, ActionKind
from tancrede.i18n import t
from tancrede.policy.mode_switch import ModePrompt
from tancrede.ui.shell import DesktopShell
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
def shell(ctx: AppContext, qtbot: QtBot) -> DesktopShell:
    window = DesktopShell(ctx)
    qtbot.addWidget(window)
    window.show()
    return window


def test_t_mode_05_indicator_visible_on_every_view(tmp_path: Path, qtbot: QtBot) -> None:
    home = tmp_path / "home"
    write_config(home, mode="open")

    def acknowledge(prompt: ModePrompt) -> bool:
        return prompt is ModePrompt.FIRST_LAUNCH_OPEN

    ctx = open_app(home, acknowledge)
    try:
        window = DesktopShell(ctx)
        qtbot.addWidget(window)
        window.show()
        for index in range(window.stack.count()):
            window.show_view(index)
            assert window.stack.currentIndex() == index
            assert window.mode_indicator.isVisible()
            assert window.mode_indicator.text() == t("mode.indicator_open")
    finally:
        ctx.close()


def test_enclave_indicator(shell: DesktopShell) -> None:
    assert shell.mode_indicator.text() == t("mode.indicator_enclave")


def test_conversation_runs_off_ui_thread_and_shows_sources(
    shell: DesktopShell, qtbot: QtBot
) -> None:
    view = shell.conversation
    view.prompt.setPlainText("When is the Orion prototype review?")
    view.send()
    qtbot.waitUntil(lambda: not view.busy, timeout=5000)
    html = view.answer.toHtml()
    assert "2027-03-15" in html and "2027-04-01" in html and "orion_kickoff.md" in html


def test_conversation_cancel_drops_the_result(shell: DesktopShell, qtbot: QtBot) -> None:
    view = shell.conversation
    view.prompt.setPlainText("When is the Orion prototype review?")
    view.send()
    view.cancel()
    assert not view.busy and view.send_button.isEnabled()
    qtbot.wait(200)
    assert "orion_kickoff.md" not in view.answer.toHtml()


def test_t_note_01_through_the_ui(shell: DesktopShell) -> None:
    view = shell.notes
    view.new_note()
    view.editor.setPlainText("Idea: use the spare bench for Helios.")
    view.save()
    view.editor.setPlainText("Idea: share the spare bench between Helios and Orion.")
    view.save()
    assert view.history.count() == 2
    view.history.setCurrentRow(1)  # oldest version, read-only
    assert view.editor.isReadOnly()
    assert view.editor.toPlainText() == "Idea: use the spare bench for Helios."
    view.save()  # ignored on an old version
    assert view.history.count() == 2
    view.search.setText("spare bench Orion")
    assert view.note_list.count() == 1


def test_excluded_note_is_refused_in_the_ui(shell: DesktopShell) -> None:
    view = shell.notes
    view.new_note()
    view.editor.setPlainText("FICTIVE-SECRET Helios budget")
    view.save()
    assert view.message.text() == t("ui.notes.excluded") and view.note_list.count() == 0


def test_t_act_01_through_the_ui(shell: DesktopShell, ctx: AppContext) -> None:
    answers = iter(["Orion", "Book the test bench", "2027-02-01", "2027-02-15"])
    shell.projects.ask_text = lambda label: next(answers)
    shell.projects.propose_project()
    assert ctx.projects.projects() == []  # nothing before confirmation
    shell.show_view(3)
    shell.proposals.confirm()
    [project] = ctx.projects.projects()

    shell.projects.refresh()
    shell.projects.project_list.setCurrentRow(0)
    shell.projects.propose_task()
    shell.proposals.confirm()
    first_task = shell.projects.tasks.topLevelItem(0)
    assert first_task is not None
    shell.projects.tasks.setCurrentItem(first_task)
    shell.projects.propose_task_due()  # proposal on task version 1
    [task] = ctx.projects.tasks(project.id)

    # The task changes before confirmation: status moved by another confirmed proposal.
    done = Action(ActionKind.SET_TASK, {"status": "done"})
    other = ctx.proposals.propose(f"task:{task.id}", done)
    ctx.proposals.confirm(other.id)

    shell.proposals.refresh()
    shell.proposals.confirm()
    assert shell.proposals.message.text() == t("ui.proposals.stale")
    [task] = ctx.projects.tasks(project.id)
    assert task.due == "2027-02-01"
    assert shell.proposals.pending.count() == 1  # the new proposal waits for a decision
    shell.proposals.confirm()
    [task] = ctx.projects.tasks(project.id)
    assert task.due == "2027-02-15"


def test_keyboard_navigation(shell: DesktopShell) -> None:
    QTest.keyClick(shell, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
    assert shell.stack.currentWidget() is shell.notes
