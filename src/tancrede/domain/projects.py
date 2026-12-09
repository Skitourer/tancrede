"""Project memory: projects and tasks, versioned (SPEC §2 item 3, §6 data)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    DONE = "done"


class TaskStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


@dataclass(frozen=True)
class Project:
    id: int
    title: str
    status: ProjectStatus
    version: int


@dataclass(frozen=True)
class Task:
    id: int
    project_id: int
    title: str
    status: TaskStatus
    due: str | None
    version: int
    provenance: str
    changed: str | None = None  # local ISO date of the last change; None when unknown
