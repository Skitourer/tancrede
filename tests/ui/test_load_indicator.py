"""Cognitive load pill in the status bar: level, reasons, click, refresh, View menu."""

from __future__ import annotations

import html
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.domain.day_load import DayLoad, LoadLevel
from tancrede.domain.proposals import Action, ActionKind
from tancrede.domain.workload import Workload
from tancrede.i18n import t
from tancrede.ui.load_indicator import LoadIndicator
from tancrede.ui.shell import DesktopShell
from tests.helpers_app import open_app, write_config

TODAY = date(2027, 3, 10)


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    yield context
    context.close()


def _workload(overdue: int = 0, due_today: int = 0, days: tuple[DayLoad, ...] = ()) -> Workload:
    return Workload(TODAY, (), overdue, due_today, 0, overdue + due_today, 0, days=days)


@pytest.mark.parametrize(
    ("workload", "level", "text"),
    [
        (_workload(), LoadLevel.NORMAL, "● Charge : normale"),
        (_workload(days=(DayLoad(TODAY, 510, 300, 210, ()),)), LoadLevel.HIGH, "◆ Charge : élevée"),
        (_workload(overdue=2), LoadLevel.OVERLOAD, "▲ Surcharge"),
    ],
)
def test_pill_shows_level_with_symbol_words_and_reasons(
    qtbot: QtBot, workload: Workload, level: LoadLevel, text: str
) -> None:
    pill = LoadIndicator()
    qtbot.addWidget(pill)
    pill.show_load(workload)
    assert pill.level is level and pill.text() == text  # not colour alone
    if level is LoadLevel.OVERLOAD:
        assert "2 tâche(s) en retard" in pill.toolTip()
    if level is LoadLevel.HIGH:
        assert "5 h de réunions" in pill.toolTip()
    if level is LoadLevel.NORMAL:
        assert t("ui.load.calm") in html.unescape(pill.toolTip())


def test_t_load_07_pill_follows_confirmed_cards(ctx: AppContext, qtbot: QtBot) -> None:
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    qtbot.waitUntil(lambda: shell.load_indicator.level is not None, timeout=5000)
    assert shell.load_indicator.level is not LoadLevel.OVERLOAD  # nothing overdue yet
    target, extra = ctx.projects.target_for(None)
    card = ctx.proposals.propose(
        target,
        Action(ActionKind.ADD_TASK, {"title": "Relire", "due": "2020-01-01", **extra}),
    )
    assert ctx.proposals.confirm(card.id).applied
    shell.chat.changed.emit()  # what a confirmed card in the chat does
    qtbot.waitUntil(lambda: shell.load_indicator.level is LoadLevel.OVERLOAD, timeout=5000)


def test_click_opens_the_morning_plan_and_menu_hides_the_pill(
    ctx: AppContext, qtbot: QtBot
) -> None:
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    shell.show()
    before = shell.chat.transcript()
    shell.load_indicator.clicked.emit()
    assert len(shell.chat.transcript()) > len(before)
    shell.load_action.setChecked(False)
    assert not shell.load_indicator.isVisible() and not shell.appearance.load_indicator
