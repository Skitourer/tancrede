"""Action proposals (SPEC §2 item 7, R3, R6).

The set of actions is closed: there is no action that sends email, sends
invitations or deletes anything. An action is applied only after the user
confirms it and the target version is checked again.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ActionKind(StrEnum):
    CREATE_PROJECT = "create_project"
    SET_PROJECT_STATUS = "set_project_status"
    ADD_TASK = "add_task"
    SET_TASK = "set_task"


class ProposalState(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    STALE = "stale"  # target changed before execution; replaced by a new proposal


NEW_PROJECT = "project:new"


@dataclass(frozen=True)
class Action:
    kind: ActionKind
    params: dict[str, Any]


@dataclass(frozen=True)
class Proposal:
    id: int
    target: str  # "project:new", "project:<id>" or "task:<id>"
    target_version: int
    action: Action
    state: ProposalState
    created_at: str
    replaced_by: int | None = None


def target_id(target: str) -> int | None:
    """Numeric id of `project:<id>` or `task:<id>`; None for `project:new` or garbage."""
    raw = target.partition(":")[2]
    return int(raw) if raw.isdigit() else None
