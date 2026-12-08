"""Proposals and confirmation (R3, T-ACT-01): nothing is written without confirmation.

`confirm` re-reads the target inside the write transaction. If its version moved
since the proposal was made, nothing is written: the proposal becomes `stale`
and a new proposal on the current version is returned for a fresh decision.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from tancrede.domain.errors import StaleVersion
from tancrede.domain.projects import ProjectStatus, TaskStatus
from tancrede.domain.proposals import (
    NEW_PROJECT,
    Action,
    ActionKind,
    Proposal,
    ProposalState,
    target_id,
)
from tancrede.persistence.database import transaction
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository

log = logging.getLogger(__name__)

USER_PROVENANCE = "user"


@dataclass(frozen=True)
class Confirmation:
    applied: bool
    proposal: Proposal
    replacement: Proposal | None = None  # new proposal when the target changed


def _title(params: dict[str, Any]) -> str:
    title = str(params.get("title", "")).strip()
    if not title:
        raise ValueError("a title is required")
    return title


def _due(value: object) -> str | None:
    if value in (None, ""):
        return None
    return date.fromisoformat(str(value)).isoformat()  # ValueError if not a date


def validate(action: Action, target: str) -> Action:
    """Normalized copy of `action`; raises `ValueError` if it cannot apply to `target`."""
    p = action.params
    match action.kind:
        case ActionKind.CREATE_PROJECT if target == NEW_PROJECT:
            return Action(action.kind, {"title": _title(p)})
        case ActionKind.SET_PROJECT_STATUS if target.startswith("project:"):
            return Action(action.kind, {"status": ProjectStatus(p.get("status")).value})
        case ActionKind.ADD_TASK if target.startswith("project:") and target != NEW_PROJECT:
            return Action(action.kind, {"title": _title(p), "due": _due(p.get("due"))})
        case ActionKind.SET_TASK if target.startswith("task:"):
            changes: dict[str, Any] = {}
            if "title" in p:
                changes["title"] = _title(p)
            if "status" in p:
                changes["status"] = TaskStatus(p["status"]).value
            if "due" in p:
                changes["due"] = _due(p["due"])
            if not changes:
                raise ValueError("nothing to change")
            return Action(action.kind, changes)
        case _:
            raise ValueError(f"action {action.kind} cannot target {target}")


class ProposalService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        proposals: ProposalRepository,
        projects: ProjectRepository,
    ) -> None:
        self._conn = conn
        self._proposals = proposals
        self._projects = projects

    def pending(self) -> list[Proposal]:
        return self._proposals.list(ProposalState.PENDING)

    def propose(self, target: str, action: Action) -> Proposal:
        """Record a readable proposal; nothing else changes."""
        checked = validate(action, target)
        version = self.target_version(target)
        if version is None:
            raise ValueError(f"unknown target {target}")
        return self._proposals.add(target, version, checked)

    def reject(self, proposal_id: int) -> Proposal:
        proposal = self._pending(proposal_id)
        self._proposals.set_state(proposal.id, ProposalState.REJECTED)
        return self._require(proposal.id)

    def confirm(self, proposal_id: int) -> Confirmation:
        with transaction(self._conn):
            proposal = self._pending(proposal_id)
            current = self.target_version(proposal.target)
            if current != proposal.target_version:
                replacement = (
                    self._proposals.add(proposal.target, current, proposal.action)
                    if current is not None
                    else None
                )
                self._proposals.set_state(
                    proposal.id, ProposalState.STALE, replacement.id if replacement else None
                )
                log.info("proposal.stale", extra={"id": proposal.id})
                return Confirmation(False, self._require(proposal.id), replacement)
            self._execute(proposal)
            self._proposals.set_state(proposal.id, ProposalState.APPLIED)
        log.info("proposal.applied", extra={"id": proposal.id})
        return Confirmation(True, self._require(proposal.id))

    def target_version(self, target: str) -> int | None:
        if target == NEW_PROJECT:
            return 0
        number = target_id(target)
        if number is None:
            return None
        if target.startswith("project:"):
            project = self._projects.get_project(number)
            return project.version if project else None
        if target.startswith("task:"):
            task = self._projects.get_task(number)
            return task.version if task else None
        return None

    def _execute(self, proposal: Proposal) -> None:
        params = proposal.action.params
        target = target_id(proposal.target) or 0  # 0 for "project:new"
        version = proposal.target_version
        match proposal.action.kind:
            case ActionKind.CREATE_PROJECT:
                self._projects.create_project(params["title"])
            case ActionKind.SET_PROJECT_STATUS:
                status = ProjectStatus(params["status"])
                self._projects.set_project_status(target, version, status)
            case ActionKind.ADD_TASK:
                self._projects.add_task(
                    target, version, params["title"], params["due"], USER_PROVENANCE
                )
            case ActionKind.SET_TASK:
                self._projects.update_task(target, version, params)

    def _pending(self, proposal_id: int) -> Proposal:
        proposal = self._require(proposal_id)
        if proposal.state is not ProposalState.PENDING:
            raise StaleVersion(f"proposal {proposal_id} is {proposal.state}")
        return proposal

    def _require(self, proposal_id: int) -> Proposal:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            raise ValueError(f"unknown proposal {proposal_id}")
        return proposal
