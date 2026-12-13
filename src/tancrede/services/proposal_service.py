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
from enum import StrEnum
from typing import Any

from tancrede.domain.errors import InvalidInput, StaleVersion
from tancrede.domain.projects import ProjectStatus, TaskStatus
from tancrede.domain.proposals import (
    EVENT_TARGET,
    MAIL_TARGET,
    NEW_APPOINTMENT,
    NEW_PROJECT,
    OUTLOOK_ACTIONS,
    Action,
    ActionKind,
    Proposal,
    ProposalState,
    target_id,
)
from tancrede.domain.strong_actions import STRONG_ACTIONS, StrongPreview
from tancrede.persistence.database import transaction
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.persistence.task_store import TaskStore
from tancrede.services.mail_actions import MailActions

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
        raise InvalidInput("title_required")
    return title


def _due(value: object) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise InvalidInput("invalid_date", value=value) from None


def _status(kind: type[StrEnum], value: object) -> str:
    try:
        return kind(value).value
    except ValueError:
        raise InvalidInput("invalid_status", value=value) from None


def validate(action: Action, target: str) -> Action:
    """Normalized copy of `action`; raises `InvalidInput` if it cannot apply to `target`."""
    p = action.params
    match action.kind:
        case ActionKind.CREATE_PROJECT if target == NEW_PROJECT:
            return Action(action.kind, {"title": _title(p)})
        case ActionKind.SET_PROJECT_STATUS if (
            target.startswith("project:") and target != NEW_PROJECT
        ):
            return Action(action.kind, {"status": _status(ProjectStatus, p.get("status"))})
        case ActionKind.ADD_TASK if target.startswith("project:") and target != NEW_PROJECT:
            return Action(action.kind, {"title": _title(p), "due": _due(p.get("due"))})
        case ActionKind.ADD_TASK if target == NEW_PROJECT:
            # Task for a project that does not exist yet: created on confirmation if still absent.
            project = str(p.get("project", "")).strip()
            if not project:
                raise InvalidInput("title_required")
            return Action(
                action.kind, {"title": _title(p), "due": _due(p.get("due")), "project": project}
            )
        case ActionKind.SET_TASK if target.startswith("task:"):
            changes: dict[str, Any] = {}
            if "title" in p:
                changes["title"] = _title(p)
            if "status" in p:
                changes["status"] = _status(TaskStatus, p["status"])
            if "due" in p:
                changes["due"] = _due(p["due"])
            if not changes:
                raise InvalidInput("nothing_to_change")
            return Action(action.kind, changes)
        case _:
            raise InvalidInput("action_target", action=action.kind, target=target)


class ProposalService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        proposals: ProposalRepository,
        projects: TaskStore,
        mail: MailActions | None = None,
    ) -> None:
        self._conn = conn
        self._proposals = proposals
        self._projects = projects
        self._mail = mail  # Outlook actions (issue #37); None when none is enabled

    @property
    def outlook_actions(self) -> frozenset[ActionKind]:
        return self._mail.enabled if self._mail else frozenset()

    def pending(self) -> list[Proposal]:
        return self._proposals.list(ProposalState.PENDING)

    def propose(self, target: str, action: Action) -> Proposal:
        """Record a readable proposal; nothing else changes."""
        checked = self._validate(action, target)
        version = self.target_version(target)
        if version is None:
            raise InvalidInput("unknown_target", target=target)
        return self._proposals.add(target, version, checked)

    def check(self, target: str, action: Action) -> None:
        """What `propose` would refuse, without recording anything (worker thread)."""
        self._validate(action, target)
        if self.target_version(target) is None:
            raise InvalidInput("unknown_target", target=target)

    def reject(self, proposal_id: int) -> Proposal:
        proposal = self._pending(proposal_id)
        self._proposals.set_state(proposal.id, ProposalState.REJECTED)
        return self._require(proposal.id)

    def confirm(self, proposal_id: int) -> Confirmation:
        if self._pending(proposal_id).action.kind in STRONG_ACTIONS:
            raise InvalidInput("strong_confirmation_required")  # only `confirm_strong`
        self._projects.refresh()  # an external store may have changed since the proposal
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

    def _validate(self, action: Action, target: str) -> Action:
        if action.kind in OUTLOOK_ACTIONS:
            if self._mail is None:
                raise InvalidInput("outlook_action_off", action=action.kind.value)
            return self._mail.validate(action, target)
        return validate(action, target)

    def strong_preview(self, proposal_id: int) -> StrongPreview:
        """What the strong dialog shows, read from Outlook now (#38); nothing is done."""
        proposal = self._strong(proposal_id)
        assert self._mail is not None
        return self._mail.preview(proposal.action, proposal.target)

    def confirm_strong(
        self, proposal_id: int, fingerprint: str, accepted_unknown: bool
    ) -> Confirmation:
        """Runs the action if Outlook still shows the confirmed preview; `StaleVersion`
        (code `strong_changed`) otherwise, and the proposal stays pending."""
        proposal = self._strong(proposal_id)
        assert self._mail is not None
        self._mail.execute_strong(proposal.action, proposal.target, fingerprint, accepted_unknown)
        self._proposals.set_state(proposal.id, ProposalState.APPLIED)
        log.info("proposal.applied", extra={"id": proposal.id})
        return Confirmation(True, self._require(proposal.id))

    def _strong(self, proposal_id: int) -> Proposal:
        proposal = self._pending(proposal_id)
        if proposal.action.kind not in STRONG_ACTIONS or self._mail is None:
            raise InvalidInput("outlook_action_off", action=proposal.action.kind.value)
        return proposal

    def target_version(self, target: str) -> int | None:
        if (
            target.startswith(MAIL_TARGET)
            or target == NEW_APPOINTMENT
            or target.startswith(EVENT_TARGET)
        ):
            return self._mail.version(target) if self._mail else None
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
            case (
                ActionKind.MAIL_READ
                | ActionKind.MAIL_MOVE
                | ActionKind.MAIL_DRAFT
                | ActionKind.APPOINTMENT
                | ActionKind.MAIL_SEND
                | ActionKind.MAIL_DELETE
                | ActionKind.MEETING_INVITE
                | ActionKind.MEETING_RESPOND
                | ActionKind.EVENT_DELETE
            ):
                if self._mail is None:
                    raise InvalidInput("outlook_action_off", action=proposal.action.kind.value)
                self._mail.execute(proposal.action, proposal.target)
            case ActionKind.CREATE_PROJECT:
                self._projects.create_project(params["title"])
            case ActionKind.SET_PROJECT_STATUS:
                status = ProjectStatus(params["status"])
                self._projects.set_project_status(target, version, status)
            case ActionKind.ADD_TASK if proposal.target == NEW_PROJECT:
                project = self._projects.find_project(params["project"])
                if project is None:
                    project = self._projects.create_project(params["project"])
                self._projects.add_task(
                    project.id, project.version, params["title"], params["due"], USER_PROVENANCE
                )
            case ActionKind.ADD_TASK:
                self._projects.add_task(
                    target, version, params["title"], params["due"], USER_PROVENANCE
                )
            case ActionKind.SET_TASK:
                self._projects.update_task(target, version, params)

    def _pending(self, proposal_id: int) -> Proposal:
        proposal = self._require(proposal_id)
        if proposal.state is not ProposalState.PENDING:
            raise StaleVersion("proposal_closed", id=proposal_id, state=proposal.state)
        return proposal

    def _require(self, proposal_id: int) -> Proposal:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            raise InvalidInput("unknown_proposal", id=proposal_id)
        return proposal
