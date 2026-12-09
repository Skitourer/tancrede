"""Rituals and stuck tasks (SPEC §14, T-RITUAL-01/02, T-STUCK-01): pure rules."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from tancrede.adapters.tame import parse_export
from tancrede.domain.projects import Task, TaskStatus
from tancrede.domain.rituals import (
    ALL_RITUALS,
    Energy,
    RitualKind,
    build_ritual,
    done_since,
    ritual_at_opening,
    stuck_tasks,
)
from tancrede.domain.workload import TaskItem, assess
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.ritual_repository import RitualRepository

MONDAY = date(2027, 3, 8)
TUESDAY = MONDAY + timedelta(days=1)


def _item(
    number: int,
    status: TaskStatus = TaskStatus.TODO,
    *,
    changed: date | None = None,
    due: date | None = None,
) -> TaskItem:
    task = Task(
        number,
        1,
        f"task {number}",
        status,
        due.isoformat() if due else None,
        1,
        "user",
        changed.isoformat() if changed else None,
    )
    return TaskItem(task, "Orion")


def _at(day: date, hour: int) -> datetime:
    return datetime.combine(day, datetime.min.time()).replace(hour=hour)


def test_t_stuck_01_untouched_open_tasks_oldest_first() -> None:
    items = [
        _item(1, TaskStatus.IN_PROGRESS, changed=TUESDAY - timedelta(days=7)),  # stuck
        _item(2, TaskStatus.IN_PROGRESS, changed=TUESDAY - timedelta(days=6)),
        _item(3, changed=TUESDAY - timedelta(days=21)),  # stuck, older
        _item(4, changed=TUESDAY - timedelta(days=20)),
        _item(5, TaskStatus.DONE, changed=TUESDAY - timedelta(days=90)),
        _item(6),  # change date unknown (older database): never called stuck
    ]
    assert [i.task.id for i in stuck_tasks(items, TUESDAY)] == [3, 1]


def test_done_since_uses_the_change_date() -> None:
    items = [
        _item(1, TaskStatus.DONE, changed=TUESDAY),
        _item(2, TaskStatus.DONE, changed=MONDAY),
        _item(3, changed=TUESDAY),
    ]
    assert [i.task.id for i in done_since(items, TUESDAY)] == [1]


def test_t_ritual_01_which_ritual_at_opening() -> None:
    nothing: dict[RitualKind, date] = {}
    assert ritual_at_opening(_at(MONDAY, 9), nothing, ALL_RITUALS) is RitualKind.WEEKLY
    weekly_done = {RitualKind.WEEKLY: MONDAY}
    assert ritual_at_opening(_at(MONDAY, 11), weekly_done, ALL_RITUALS) is None  # it was the plan
    assert ritual_at_opening(_at(MONDAY, 18), weekly_done, ALL_RITUALS) is RitualKind.EVENING
    assert ritual_at_opening(_at(TUESDAY, 9), weekly_done, ALL_RITUALS) is RitualKind.MORNING
    morning_done = {**weekly_done, RitualKind.MORNING: TUESDAY}
    assert ritual_at_opening(_at(TUESDAY, 12), morning_done, ALL_RITUALS) is None
    evening_done = {**morning_done, RitualKind.EVENING: TUESDAY}
    assert ritual_at_opening(_at(TUESDAY, 22), evening_done, ALL_RITUALS) is None
    # A week without opening: the weekly review comes first on any later day.
    assert ritual_at_opening(_at(MONDAY + timedelta(days=9), 9), weekly_done, ALL_RITUALS) is (
        RitualKind.WEEKLY
    )


def test_disabled_rituals_are_never_offered() -> None:
    only_evening = frozenset({RitualKind.EVENING})
    assert ritual_at_opening(_at(MONDAY, 9), {}, only_evening) is None
    assert ritual_at_opening(_at(MONDAY, 19), {}, only_evening) is RitualKind.EVENING
    assert ritual_at_opening(_at(MONDAY, 19), {}, frozenset()) is None


def test_t_ritual_02_contents() -> None:
    items = [
        _item(1, due=TUESDAY - timedelta(days=1), changed=MONDAY),  # overdue
        _item(2, due=TUESDAY, changed=MONDAY),  # today
        _item(3, due=TUESDAY + timedelta(days=3), changed=TUESDAY),
        _item(4, TaskStatus.IN_PROGRESS, changed=TUESDAY - timedelta(days=10)),  # stuck
        _item(5, TaskStatus.DONE, changed=TUESDAY),
        _item(6, TaskStatus.DONE, changed=TUESDAY - timedelta(days=5)),
        _item(7, due=TUESDAY + timedelta(days=30), changed=TUESDAY),
    ]
    workload = assess(items, TUESDAY)
    morning = build_ritual(RitualKind.MORNING, items, workload)
    assert [p.item.task.id for p in morning.focus] == [1, 2, 4]
    assert [i.task.id for i in morning.stuck] == [4]
    evening = build_ritual(RitualKind.EVENING, items, workload)
    assert [i.task.id for i in evening.done] == [5]
    assert [p.item.task.id for p in evening.carry_over] == [1, 2]
    weekly = build_ritual(RitualKind.WEEKLY, items, workload)
    assert [i.task.id for i in weekly.done] == [5, 6]
    assert [p.item.task.id for p in weekly.coming] == [2, 3]


def test_task_change_date_recorded_by_both_stores(memory_db: sqlite3.Connection) -> None:
    days = iter([MONDAY, TUESDAY])
    repo = ProjectRepository(memory_db, today=lambda: next(days))
    project = repo.create_project("Orion")
    task = repo.add_task(project.id, project.version, "Draft the plan", None, "user")
    assert task.changed == MONDAY.isoformat()
    repo.update_task(task.id, task.version, {"status": TaskStatus.IN_PROGRESS.value})
    updated = repo.get_task(task.id)
    assert updated is not None and updated.changed == TUESDAY.isoformat()
    export = '[{"uuid": "u-1", "description": "x", "status": "pending",'
    export += ' "modified": "20270309T080000Z"}]'
    assert parse_export(export)[0].changed is not None


def test_ritual_runs_are_kept_per_kind(memory_db: sqlite3.Connection) -> None:
    runs = RitualRepository(memory_db)
    runs.mark(RitualKind.MORNING, MONDAY)
    runs.mark(RitualKind.MORNING, TUESDAY)
    runs.mark(RitualKind.WEEKLY, MONDAY)
    assert runs.shown() == {RitualKind.MORNING: TUESDAY, RitualKind.WEEKLY: MONDAY}


def test_t_energy_01_energy_sets_the_focus_length() -> None:
    items = [_item(n, due=TUESDAY + timedelta(days=n)) for n in range(1, 7)]
    workload = assess(items, TUESDAY)
    low = build_ritual(RitualKind.MORNING, items, workload, Energy.LOW, ask_energy=True)
    assert len(low.focus) == 1 and not low.ask_energy
    assert len(build_ritual(RitualKind.MORNING, items, workload, Energy.HIGH).focus) == 5
    unknown = build_ritual(RitualKind.MORNING, items, workload, ask_energy=True)
    assert len(unknown.focus) == 3 and unknown.ask_energy


def test_energy_check_in_kept_per_day(memory_db: sqlite3.Connection) -> None:
    runs = RitualRepository(memory_db)
    assert runs.energy(TUESDAY) is None
    runs.set_energy(TUESDAY, Energy.LOW)
    runs.set_energy(TUESDAY, Energy.NORMAL)
    assert runs.energy(TUESDAY) is Energy.NORMAL and runs.energy(MONDAY) is None
