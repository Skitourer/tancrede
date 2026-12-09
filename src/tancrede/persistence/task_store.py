"""Where projects and tasks live (SPEC §6, §16): one protocol, two stores.

`ProjectRepository` keeps them in Tancrède's database; `TameTaskStore` in the person's
TAME list. Writes run inside `ProposalService.confirm` and check the version (R3).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from tancrede.domain.projects import Project, ProjectStatus, Task


class TaskStore(Protocol):
    def refresh(self) -> None:
        """Drop any cached state: the next read sees the current data (before a write)."""
        ...

    def get_project(self, project_id: int) -> Project | None: ...

    def find_project(self, title: str) -> Project | None: ...

    def list_projects(self) -> list[Project]: ...

    def get_task(self, task_id: int) -> Task | None: ...

    def list_tasks(self, project_id: int) -> list[Task]: ...

    def create_project(self, title: str) -> Project: ...

    def set_project_status(self, project_id: int, version: int, status: ProjectStatus) -> None: ...

    def add_task(
        self, project_id: int, version: int, title: str, due: str | None, provenance: str
    ) -> Task: ...

    def update_task(
        self, task_id: int, version: int, changes: Mapping[str, str | None]
    ) -> None: ...
