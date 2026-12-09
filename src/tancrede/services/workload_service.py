"""Daily brief data (SPEC §14): open tasks of active projects, pending proposals, and
today's events when a calendar is connected (SPEC §17)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date

from tancrede.domain.errors import SourceUnavailable
from tancrede.domain.projects import ProjectStatus
from tancrede.domain.proposals import ProposalState
from tancrede.domain.workload import TaskItem, Workload, assess
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.persistence.task_store import TaskStore
from tancrede.services.calendar_service import CalendarService

log = logging.getLogger(__name__)


class WorkloadService:
    def __init__(
        self,
        projects: TaskStore,
        proposals: ProposalRepository,
        today: Callable[[], date] = date.today,
        calendar: CalendarService | None = None,
    ) -> None:
        self._projects = projects
        self._proposals = proposals
        self._today = today
        self.calendar = calendar

    def today(self) -> date:
        return self._today()

    def items(self) -> list[TaskItem]:
        """Tasks of active projects, done ones included."""
        return [
            TaskItem(task, project.title)
            for project in self._projects.list_projects()
            if project.status is ProjectStatus.ACTIVE
            for task in self._projects.list_tasks(project.id)
        ]

    def assess(self, items: list[TaskItem] | None = None) -> Workload:
        items = self.items() if items is None else items
        pending = len(self._proposals.list(ProposalState.PENDING))
        workload = assess(items, self._today(), pending)
        if self.calendar is None:
            return workload
        try:
            events = self.calendar.day(workload.today)
        except SourceUnavailable as exc:  # shown in the brief; tasks still work
            log.info("calendar.unavailable", extra={"code": exc.code})
            return replace(workload, calendar_unavailable=True)
        return replace(workload, events=tuple(events))
