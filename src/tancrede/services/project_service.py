"""Project memory, read side; every change goes through `ProposalService` (R3)."""

from __future__ import annotations

from tancrede.domain.projects import Project, Task
from tancrede.domain.proposals import NEW_PROJECT
from tancrede.domain.text import normalize
from tancrede.i18n import t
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

    def target_for(self, name: str | None) -> tuple[str, dict[str, str]]:
        """Proposal target for a task: `project:<id>` of a known project (accents and case
        ignored), else a new project with that name, the inbox project when no name."""
        if name:
            wanted = normalize(name)
            for project in self.projects():
                if normalize(project.title) == wanted:
                    return f"project:{project.id}", {}
            return NEW_PROJECT, {"project": name}
        return NEW_PROJECT, {"project": t("assistant.inbox_project")}
