"""Cognitive load: priorities and overload, computed by deterministic rules (SPEC §14)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import IntEnum

from tancrede.domain.calendar import CalendarEvent
from tancrede.domain.day_load import DayLoad, LoadAssessment, LoadLevel, WorkHours, load_level
from tancrede.domain.projects import Task, TaskStatus

SOON_DAYS = 7  # "due within 7 days" (SPEC §14)
WEEKLY_LIMIT = 5  # more open tasks due within 7 days = overload (SPEC §14, MVP value)


class Urgency(IntEnum):
    """Priority order of SPEC §14; lower value comes first."""

    OVERDUE = 0
    TODAY = 1
    IN_PROGRESS = 2
    SOON = 3
    LATER = 4


@dataclass(frozen=True)
class TaskItem:
    task: Task
    project: str


@dataclass(frozen=True)
class Priority:
    item: TaskItem
    urgency: Urgency
    due: date | None


@dataclass(frozen=True)
class Workload:
    today: date
    priorities: tuple[Priority, ...]
    overdue: int
    due_today: int
    due_soon: int  # open tasks due from today to today + SOON_DAYS
    open_tasks: int
    pending_proposals: int
    events: tuple[CalendarEvent, ...] = ()  # today's events, when a calendar is connected
    calendar_unavailable: bool = False
    days: tuple[DayLoad, ...] = ()  # meeting load of today and the next working days
    hours: WorkHours = WorkHours()

    @property
    def load(self) -> LoadAssessment:
        return load_level(
            overdue=self.overdue,
            due_today=self.due_today,
            due_soon=self.due_soon,
            weekly_limit=WEEKLY_LIMIT,
            days=self.days,
            hours=self.hours,
        )

    @property
    def overloaded(self) -> bool:
        return self.load.level is LoadLevel.OVERLOAD


def _due(task: Task) -> date | None:
    try:
        return date.fromisoformat(task.due) if task.due else None
    except ValueError:
        return None


def _urgency(task: Task, due: date | None, today: date) -> Urgency:
    if due is not None and due < today:
        return Urgency.OVERDUE
    if due == today:
        return Urgency.TODAY
    if task.status is TaskStatus.IN_PROGRESS:
        return Urgency.IN_PROGRESS
    if due is not None and (due - today).days <= SOON_DAYS:
        return Urgency.SOON
    return Urgency.LATER


def assess(items: Iterable[TaskItem], today: date, pending_proposals: int = 0) -> Workload:
    """Open tasks sorted by priority, with the counts shown in the daily brief."""
    priorities: list[Priority] = []
    for item in items:
        if item.task.status is TaskStatus.DONE:
            continue
        due = _due(item.task)
        priorities.append(Priority(item, _urgency(item.task, due, today), due))
    priorities.sort(key=lambda p: (p.urgency, p.due or date.max, p.item.task.id))
    soon = [p for p in priorities if p.due is not None and 0 <= (p.due - today).days <= SOON_DAYS]
    return Workload(
        today=today,
        priorities=tuple(priorities),
        overdue=sum(p.urgency is Urgency.OVERDUE for p in priorities),
        due_today=sum(p.urgency is Urgency.TODAY for p in priorities),
        due_soon=len(soon),
        open_tasks=len(priorities),
        pending_proposals=pending_proposals,
    )
