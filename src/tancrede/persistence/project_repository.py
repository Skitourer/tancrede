"""Projects and tasks. Every change bumps the version of what it touches (R3)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from datetime import date

from tancrede.domain.errors import InvalidInput, StaleVersion
from tancrede.domain.projects import Project, ProjectStatus, Task, TaskStatus

TASK_FIELDS = frozenset({"title", "status", "due"})


class ProjectRepository:
    """Writes expect to run inside the caller's transaction (see `ProposalService`)."""

    def __init__(self, conn: sqlite3.Connection, today: Callable[[], date] = date.today) -> None:
        self._conn = conn
        self._today = today

    def _day(self) -> str:
        return self._today().isoformat()

    def refresh(self) -> None:
        """Nothing cached: every read goes to the database."""

    def get_project(self, project_id: int) -> Project | None:
        row = self._conn.execute(
            "SELECT id, title, status, version FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        return _project(row) if row else None

    def find_project(self, title: str) -> Project | None:
        """Project with this exact title, case ignored (the first one if several)."""
        row = self._conn.execute(
            "SELECT id, title, status, version FROM projects"
            " WHERE title = ? COLLATE NOCASE ORDER BY id LIMIT 1",
            (title.strip(),),
        ).fetchone()
        return _project(row) if row else None

    def list_projects(self) -> list[Project]:
        rows = self._conn.execute(
            "SELECT id, title, status, version FROM projects ORDER BY title COLLATE NOCASE"
        ).fetchall()
        return [_project(r) for r in rows]

    def get_task(self, task_id: int) -> Task | None:
        row = self._conn.execute(
            "SELECT id, project_id, title, status, due, version, provenance, changed_on FROM tasks"
            " WHERE id = ?",
            (task_id,),
        ).fetchone()
        return _task(row) if row else None

    def list_tasks(self, project_id: int) -> list[Task]:
        rows = self._conn.execute(
            "SELECT id, project_id, title, status, due, version, provenance, changed_on FROM tasks"
            " WHERE project_id = ? ORDER BY due IS NULL, due, id",
            (project_id,),
        ).fetchall()
        return [_task(r) for r in rows]

    def create_project(self, title: str) -> Project:
        cur = self._conn.execute(
            "INSERT INTO projects (title, status, version) VALUES (?, ?, 1)",
            (title, ProjectStatus.ACTIVE.value),
        )
        return self._require_project(int(cur.lastrowid or 0))

    def set_project_status(self, project_id: int, version: int, status: ProjectStatus) -> None:
        self._bump(
            "UPDATE projects SET status = ?, version = version + 1 WHERE id = ? AND version = ?",
            (status.value, project_id, version),
            f"project:{project_id}",
        )

    def add_task(
        self, project_id: int, version: int, title: str, due: str | None, provenance: str
    ) -> Task:
        # Adding a task changes the project: its version moves too.
        self._bump(
            "UPDATE projects SET version = version + 1 WHERE id = ? AND version = ?",
            (project_id, version),
            f"project:{project_id}",
        )
        cur = self._conn.execute(
            "INSERT INTO tasks (project_id, title, status, due, version, provenance, changed_on)"
            " VALUES (?, ?, ?, ?, 1, ?, ?)",
            (project_id, title, TaskStatus.TODO.value, due, provenance, self._day()),
        )
        task = self.get_task(int(cur.lastrowid or 0))
        assert task is not None
        return task

    def update_task(self, task_id: int, version: int, changes: Mapping[str, str | None]) -> None:
        fields = sorted(changes)
        if not fields or not set(fields) <= TASK_FIELDS:
            raise InvalidInput("task_fields", fields=", ".join(fields))
        assignments = ", ".join(f"{name} = ?" for name in fields)  # names from TASK_FIELDS only
        self._bump(
            f"UPDATE tasks SET {assignments}, version = version + 1, changed_on = ?"  # noqa: S608
            " WHERE id = ? AND version = ?",
            (*[changes[name] for name in fields], self._day(), task_id, version),
            f"task:{task_id}",
        )

    def _bump(self, sql: str, params: tuple[object, ...], what: str) -> None:
        if self._conn.execute(sql, params).rowcount != 1:
            raise StaleVersion("target_changed", target=what)

    def _require_project(self, project_id: int) -> Project:
        project = self.get_project(project_id)
        assert project is not None
        return project


def _project(row: sqlite3.Row) -> Project:
    return Project(row["id"], row["title"], ProjectStatus(row["status"]), row["version"])


def _task(row: sqlite3.Row) -> Task:
    return Task(
        row["id"],
        row["project_id"],
        row["title"],
        TaskStatus(row["status"]),
        row["due"],
        row["version"],
        row["provenance"],
        row["changed_on"],
    )
