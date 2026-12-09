"""Daily brief data (SPEC §14): open tasks of active projects, pending proposals."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from tancrede.domain.projects import ProjectStatus
from tancrede.domain.proposals import ProposalState
from tancrede.domain.workload import TaskItem, Workload, assess
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository


class WorkloadService:
    def __init__(
        self,
        projects: ProjectRepository,
        proposals: ProposalRepository,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._projects = projects
        self._proposals = proposals
        self._today = today

    def today(self) -> date:
        return self._today()

    def assess(self) -> Workload:
        items = [
            TaskItem(task, project.title)
            for project in self._projects.list_projects()
            if project.status is ProjectStatus.ACTIVE
            for task in self._projects.list_tasks(project.id)
        ]
        pending = len(self._proposals.list(ProposalState.PENDING))
        return assess(items, self._today(), pending)
