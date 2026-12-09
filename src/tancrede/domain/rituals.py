"""Rituals and stuck tasks (SPEC §14): deterministic, no model, no database.

Morning plan, evening review and weekly review are built from the same task list as
the daily brief. Which one is shown when the window opens depends only on the clock
and on the rituals already shown, so the behaviour is predictable and testable.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from tancrede.domain.projects import TaskStatus
from tancrede.domain.workload import Priority, TaskItem, Urgency, Workload

EVENING_HOUR = 17  # from 17:00 the opening offers the evening review (maintainer's choice)
FOCUS_COUNT = 3  # a short list is the point of a morning plan
# Focus list length by energy level (T-ENERGY-01): low energy, one thing at a time.
STUCK_IN_PROGRESS_DAYS = 7  # started, then untouched for a week
STUCK_OPEN_DAYS = 21  # not started and untouched for three weeks
WEEK_DAYS = 7


class Energy(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


FOCUS_BY_ENERGY = {Energy.LOW: 1, Energy.NORMAL: FOCUS_COUNT, Energy.HIGH: 5}


class RitualKind(StrEnum):
    MORNING = "morning"
    EVENING = "evening"
    WEEKLY = "weekly"


ALL_RITUALS = frozenset(RitualKind)


@dataclass(frozen=True)
class Ritual:
    kind: RitualKind
    workload: Workload
    focus: tuple[Priority, ...] = ()  # morning: the first priorities of the day
    stuck: tuple[TaskItem, ...] = ()
    done: tuple[TaskItem, ...] = ()  # evening: done today; weekly: done in the last 7 days
    carry_over: tuple[Priority, ...] = ()  # evening: still open, due today or overdue
    coming: tuple[Priority, ...] = ()  # weekly: due within the next 7 days
    energy: Energy | None = None  # morning: today's check-in, when given
    ask_energy: bool = False  # morning: check-in on and not given yet today


def _changed(item: TaskItem) -> date | None:
    try:
        return date.fromisoformat(item.task.changed) if item.task.changed else None
    except ValueError:
        return None


def stuck_tasks(items: Iterable[TaskItem], today: date) -> tuple[TaskItem, ...]:
    """Open tasks untouched for too long, oldest first; unknown change dates are skipped."""
    found: list[tuple[date, TaskItem]] = []
    for item in items:
        changed = _changed(item)
        if changed is None or item.task.status is TaskStatus.DONE:
            continue
        idle = (today - changed).days
        limit = (
            STUCK_IN_PROGRESS_DAYS
            if item.task.status is TaskStatus.IN_PROGRESS
            else STUCK_OPEN_DAYS
        )
        if idle >= limit:
            found.append((changed, item))
    found.sort(key=lambda pair: (pair[0], pair[1].task.id))
    return tuple(item for _, item in found)


def done_since(items: Iterable[TaskItem], since: date) -> tuple[TaskItem, ...]:
    return tuple(
        item
        for item in items
        if item.task.status is TaskStatus.DONE
        and (changed := _changed(item)) is not None
        and changed >= since
    )


def build_ritual(
    kind: RitualKind,
    items: Iterable[TaskItem],
    workload: Workload,
    energy: Energy | None = None,
    *,
    ask_energy: bool = False,
) -> Ritual:
    tasks = list(items)
    today = workload.today
    stuck = stuck_tasks(tasks, today)
    match kind:
        case RitualKind.MORNING:
            count = FOCUS_BY_ENERGY[energy] if energy else FOCUS_COUNT
            return Ritual(
                kind,
                workload,
                focus=workload.priorities[:count],
                stuck=stuck,
                energy=energy,
                ask_energy=ask_energy and energy is None,
            )
        case RitualKind.EVENING:
            late = (Urgency.OVERDUE, Urgency.TODAY)
            carry = tuple(p for p in workload.priorities if p.urgency in late)
            return Ritual(kind, workload, done=done_since(tasks, today), carry_over=carry)
        case RitualKind.WEEKLY:
            horizon = today + timedelta(days=WEEK_DAYS)
            coming = tuple(
                p for p in workload.priorities if p.due is not None and today <= p.due <= horizon
            )
            done = done_since(tasks, today - timedelta(days=WEEK_DAYS))
            return Ritual(kind, workload, stuck=stuck, done=done, coming=coming)


def ritual_at_opening(
    now: datetime, shown: Mapping[RitualKind, date], enabled: frozenset[RitualKind]
) -> RitualKind | None:
    """The ritual to show when the window opens, at most one per kind and period.

    Weekly review: first opening of the ISO week. Evening review: first opening from
    17:00. Morning plan: first opening of the day before 17:00.
    """
    today = now.date()
    week_start = today - timedelta(days=today.weekday())
    weekly = shown.get(RitualKind.WEEKLY)
    if RitualKind.WEEKLY in enabled and (weekly is None or weekly < week_start):
        return RitualKind.WEEKLY
    if now.hour >= EVENING_HOUR:
        evening_due = shown.get(RitualKind.EVENING) != today
        return RitualKind.EVENING if RitualKind.EVENING in enabled and evening_due else None
    morning_due = shown.get(RitualKind.MORNING) != today and weekly != today
    return RitualKind.MORNING if RitualKind.MORNING in enabled and morning_due else None
