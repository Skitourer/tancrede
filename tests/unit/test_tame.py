"""TAME export parsing and the store's mapping, with a scripted `tk` (SPEC §16)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from collections.abc import Sequence

import pytest

from tancrede.adapters import tame as tame_module
from tancrede.adapters.tame import TameCli, TameTaskStore, parse_export, tame_project_name
from tancrede.domain.errors import StaleVersion, TaskStoreError
from tancrede.domain.projects import ProjectStatus, TaskStatus
from tancrede.persistence.tame_link_repository import TameLinkRepository

INBOX = "Boîte de réception"


def _task(uuid: str, **fields: object) -> dict[str, object]:
    base: dict[str, object] = {
        "uuid": uuid,
        "description": f"tâche {uuid}",
        "status": "pending",
        "modified": "20270310T080000Z",
    }
    return base | fields


class ScriptedTk:
    """Answers `export` with the current tasks; records every other command."""

    def __init__(self, tasks: list[dict[str, object]]) -> None:
        self.tasks = tasks
        self.commands: list[list[str]] = []

    def __call__(self, args: Sequence[str]) -> str:
        if list(args) == ["status:all", "export"]:
            return json.dumps(self.tasks)
        self.commands.append(list(args))
        if args[0] == "add":
            title = args[list(args).index("--") + 1]
            project = next((a[8:] for a in args if a.startswith("project:")), None)
            self.tasks.append(_task(f"new{len(self.tasks)}", description=title, project=project))
        return ""


@pytest.fixture
def links(memory_db: sqlite3.Connection) -> TameLinkRepository:
    return TameLinkRepository(memory_db)


def _store(tk: ScriptedTk, links: TameLinkRepository) -> TameTaskStore:
    return TameTaskStore(tk, links, INBOX, clock=lambda: 0.0)


def test_export_parsing_maps_status_dates_and_skips_deleted() -> None:
    text = json.dumps(
        [
            _task("a", project="Orion", due="20270312T230000Z", start="20270310T090000Z"),
            _task("b", status="completed"),
            _task("c", status="deleted"),
            {"no": "uuid"},
        ]
    )
    tasks = parse_export(text)
    assert [t.uuid for t in tasks] == ["a", "b"]
    assert tasks[0].started and tasks[0].project == "Orion" and tasks[0].due is not None
    with pytest.raises(TaskStoreError):
        parse_export("pas du json")


def test_version_changes_with_content_even_in_the_same_second() -> None:
    first = parse_export(json.dumps([_task("a")]))[0]
    renamed = parse_export(json.dumps([_task("a", description="autre")]))[0]
    assert first.version != renamed.version


def test_project_names_have_no_spaces() -> None:
    assert tame_project_name("Projet  Orion") == "Projet-Orion"
    with pytest.raises(TaskStoreError):
        tame_project_name("  ")


def test_projects_tasks_and_inbox(links: TameLinkRepository) -> None:
    tk = ScriptedTk(
        [_task("a", project="Orion"), _task("b"), _task("c", project="Orion", status="completed")]
    )
    store = _store(tk, links)
    projects = store.list_projects()
    assert [p.title for p in projects] == [INBOX, "Orion"]
    orion = projects[1]
    assert [t.status for t in store.list_tasks(orion.id)] == [TaskStatus.TODO, TaskStatus.DONE]
    assert store.find_project("orion") == orion
    assert store.find_project(INBOX) == projects[0]
    assert store.list_projects()[1].id == orion.id  # ids are stable


def test_t_tame_03_title_after_double_dash(links: TameLinkRepository) -> None:
    tk = ScriptedTk([_task("a", project="Orion")])
    store = _store(tk, links)
    orion = store.list_projects()[0]
    task = store.add_task(orion.id, orion.version, "payer due:fri +x", "2027-03-12", "user")
    assert tk.commands == [["add", "project:Orion", "due:2027-03-12", "--", "payer due:fri +x"]]
    assert task.title == "payer due:fri +x"


def test_t_tame_02_stale_version_writes_nothing(links: TameLinkRepository) -> None:
    tk = ScriptedTk([_task("a", project="Orion")])
    store = _store(tk, links)
    task = store.list_tasks(store.list_projects()[0].id)[0]
    tk.tasks[0]["description"] = "changée dans tk"
    store.refresh()
    with pytest.raises(StaleVersion):
        store.update_task(task.id, task.version, {"status": "done"})
    assert tk.commands == []


def test_status_changes_use_tame_commands(links: TameLinkRepository) -> None:
    tk = ScriptedTk(
        [_task("a"), _task("b", start="20270310T090000Z"), _task("c", status="completed")]
    )
    store = _store(tk, links)
    a, b, c = (store.get_task(links.id_for("task", u)) for u in "abc")
    assert a is not None and b is not None and c is not None
    store.update_task(a.id, a.version, {"status": "in_progress", "due": None, "title": "neuf"})
    store.update_task(b.id, b.version, {"status": "todo"})
    assert tk.commands == [
        ["a", "modify", "due:", "--", "neuf"],
        ["a", "start", "--yes"],
        ["b", "stop"],
    ]
    with pytest.raises(TaskStoreError):
        store.update_task(c.id, c.version, {"status": "todo"})


def test_local_project_and_status(links: TameLinkRepository) -> None:
    store = _store(ScriptedTk([]), links)
    helios = store.create_project("Projet Helios")
    assert helios.title == "Projet-Helios" and helios.status is ProjectStatus.ACTIVE
    store.set_project_status(helios.id, helios.version, ProjectStatus.PAUSED)
    paused = store.get_project(helios.id)
    assert paused is not None and paused.status is ProjectStatus.PAUSED
    with pytest.raises(StaleVersion):
        store.set_project_status(helios.id, helios.version, ProjectStatus.DONE)


@pytest.mark.parametrize(("platform", "flags"), [("win32", 0x08000000), ("linux", 0)])
def test_tk_runs_without_a_console_window(
    platform: str, flags: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Bug: from tancrede-ui (no console), every chat request flashed a terminal window,
    # one per `tk` call. 0x08000000 is CREATE_NO_WINDOW (Win32 process creation flags).
    seen: dict[str, object] = {}

    def fake_run(command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        seen.update(options)
        return subprocess.CompletedProcess(command, 0, "[]", "")

    monkeypatch.setattr(tame_module.sys, "platform", platform)
    monkeypatch.setattr(tame_module.subprocess, "run", fake_run)
    TameCli("tk")(["status:all", "export"])
    assert seen["creationflags"] == flags
