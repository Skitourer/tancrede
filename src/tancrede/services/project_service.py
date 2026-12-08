"""Project memory, read side; every change goes through `ProposalService` (R3)."""

from __future__ import annotations

from tancrede.domain.projects import Project, Task
from tancrede.persistence.project_repository import ProjectRepository


class ProjectService:
    def __init__(self, projects: ProjectRepository) -> None:
        self._projects = projects

    def projects(self) -> list[Project]:
        return self._projects.list_projects()

    def tasks(self, project_id: int) -> list[Task]:
        return self._projects.list_tasks(project_id)

    def project(self, project_id: int) -> Project | None:
        return self._projects.get_project(project_id)

    def task(self, task_id: int) -> Task | None:
        return self._projects.get_task(task_id)
