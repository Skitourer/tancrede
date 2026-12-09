"""Tasks in a real TAME list (`tk`, temporary TAME_HOME): T-TAME-01…04 end to end."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from tancrede.adapters.tame import TameCli
from tancrede.app.bootstrap import AppContext
from tancrede.domain.errors import TaskStoreError
from tancrede.domain.projects import TaskStatus
from tancrede.domain.proposals import Action, ActionKind
from tests.helpers_app import MOCK, open_app, write_config

TK = shutil.which("tk")
pytestmark = pytest.mark.skipif(TK is None, reason="tame-tasks (dev dependency) not installed")


def _tame_config(command: str, home: Path) -> str:
    return (
        f'{MOCK}\n[tasks]\nstore = "tame"\n'
        f"tame_command = {json.dumps(command)}\ntame_home = {json.dumps(home.as_posix())}\n"
    )


@pytest.fixture
def tame_home(tmp_path: Path) -> Path:
    return tmp_path / "tame"


@pytest.fixture
def ctx(tmp_path: Path, tame_home: Path) -> Iterator[AppContext]:
    assert TK is not None
    TameCli(TK, tame_home)(["add", "project:Orion", "due:2027-03-12", "--", "Réserver le banc"])
    home = tmp_path / "home"
    write_config(home, gateways=_tame_config(TK, tame_home))
    context = open_app(home)
    yield context
    context.close()


def _export(tame_home: Path) -> list[dict[str, object]]:
    assert TK is not None
    return json.loads(TameCli(TK, tame_home)(["status:all", "export"]))


def test_t_tame_01_reads_and_writes_the_tame_list(ctx: AppContext, tame_home: Path) -> None:
    [orion] = [p for p in ctx.projects.projects() if p.title == "Orion"]
    [task] = ctx.projects.tasks(orion.id)
    assert task.title == "Réserver le banc" and task.due is not None

    add = ctx.proposals.propose(
        f"project:{orion.id}",
        Action(ActionKind.ADD_TASK, {"title": "payer due:fri +x", "due": "2027-03-15"}),
    )
    done = ctx.proposals.propose(f"task:{task.id}", Action(ActionKind.SET_TASK, {"status": "done"}))
    assert len(_export(tame_home)) == 1  # nothing written before confirmation
    assert ctx.proposals.confirm(add.id).applied
    assert ctx.proposals.confirm(done.id).applied
    tasks = {str(t["description"]): t for t in _export(tame_home)}
    assert tasks["payer due:fri +x"]["project"] == "Orion"  # T-TAME-03: text, not attributes
    assert "tags" not in tasks["payer due:fri +x"]
    assert tasks["Réserver le banc"]["status"] == "completed"
    assert [t.status for t in ctx.projects.tasks(orion.id)].count(TaskStatus.DONE) == 1


def test_new_project_through_the_inbox_and_new_project(ctx: AppContext, tame_home: Path) -> None:
    target, extra = ctx.projects.target_for("Projet Helios")
    card = ctx.proposals.propose(target, Action(ActionKind.ADD_TASK, {"title": "Lancer", **extra}))
    assert ctx.proposals.confirm(card.id).applied
    target, extra = ctx.projects.target_for(None)
    card = ctx.proposals.propose(target, Action(ActionKind.ADD_TASK, {"title": "Ranger", **extra}))
    assert ctx.proposals.confirm(card.id).applied
    projects = {str(t["description"]): t.get("project") for t in _export(tame_home)}
    assert projects["Lancer"] == "Projet-Helios" and projects["Ranger"] is None


def test_t_tame_02_change_in_tk_makes_the_card_stale(ctx: AppContext, tame_home: Path) -> None:
    assert TK is not None
    [orion] = [p for p in ctx.projects.projects() if p.title == "Orion"]
    [task] = ctx.projects.tasks(orion.id)
    card = ctx.proposals.propose(f"task:{task.id}", Action(ActionKind.SET_TASK, {"status": "done"}))
    uuid = str(_export(tame_home)[0]["uuid"])
    TameCli(TK, tame_home)([uuid, "modify", "--", "Réserver le grand banc"])
    result = ctx.proposals.confirm(card.id)
    assert not result.applied and result.replacement is not None
    assert _export(tame_home)[0]["status"] == "pending"


def test_t_tame_04_missing_tk_is_a_clear_error(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home, gateways=_tame_config(str(tmp_path / "no-such-tk"), tmp_path / "tame"))
    with pytest.raises(TaskStoreError, match="introuvable"):
        open_app(home)
