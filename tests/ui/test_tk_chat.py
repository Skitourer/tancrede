"""`/tk` in the chat window: output shown, tk's question answered with Yes."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from tancrede.adapters.tame import TameCli
from tancrede.app.bootstrap import AppContext
from tancrede.ui.chat_view import ChatView
from tests.helpers_app import open_app, write_config
from tests.integration.test_tame import TK, tame_config, tame_export

pytestmark = pytest.mark.skipif(TK is None, reason="tame-tasks (dev dependency) not installed")


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    assert TK is not None
    tame_home = tmp_path / "tame"
    TameCli(TK, tame_home)(["add", "--", "Réserver le banc"])
    home = tmp_path / "home"
    write_config(home, gateways=tame_config(TK, tame_home))
    context = open_app(home)
    yield context
    context.close()


def test_tk_output_and_question_in_the_chat(ctx: AppContext, tmp_path: Path, qtbot: QtBot) -> None:
    view = ChatView(ctx.agent, ctx.projects)
    qtbot.addWidget(view)
    view.prompt.setPlainText("/tk next")
    view.send()
    qtbot.waitUntil(lambda: not view.busy, timeout=10_000)
    assert "Réserver le banc" in view.transcript() and "<pre" in view.transcript()

    view.prompt.setPlainText("/tk 1 delete")
    view.send()
    qtbot.waitUntil(lambda: not view.busy and bool(view.cards()), timeout=10_000)
    [card] = view.cards()
    assert card.confirm_button.text() == "Oui"
    card.confirm()
    qtbot.waitUntil(lambda: not view.busy, timeout=10_000)
    assert [t["status"] for t in tame_export(tmp_path / "tame")] == ["deleted"]
