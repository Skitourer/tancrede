"""R3 and T-ACT-01: confirmation, then version check before any write."""

from __future__ import annotations

import json
import sqlite3

import pytest

from tancrede.domain.errors import InvalidInput, StaleVersion
from tancrede.domain.projects import TaskStatus
from tancrede.domain.proposals import NEW_PROJECT, Action, ActionKind, ProposalState
from tancrede.domain.strong_actions import STRONG_ACTIONS
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.services.proposal_service import ProposalService
from tests.conftest import SYNTHETIC

STALE = json.loads((SYNTHETIC / "proposals" / "stale_target.json").read_text("utf-8"))


@pytest.fixture
def service(memory_db: sqlite3.Connection) -> ProposalService:
    return ProposalService(memory_db, ProposalRepository(memory_db), ProjectRepository(memory_db))


@pytest.fixture
def projects(memory_db: sqlite3.Connection) -> ProjectRepository:
    return ProjectRepository(memory_db)


def _apply(service: ProposalService, target: str, kind: ActionKind, **params: object) -> None:
    assert service.confirm(service.propose(target, Action(kind, dict(params))).id).applied


def _orion_task(service: ProposalService, projects: ProjectRepository) -> int:
    task = STALE["task_at_proposal"]
    _apply(service, NEW_PROJECT, ActionKind.CREATE_PROJECT, title="Orion")
    [project] = projects.list_projects()
    _apply(
        service,
        f"project:{project.id}",
        ActionKind.ADD_TASK,
        title=task["title"],
        due=task["due"],
    )
    [created] = projects.list_tasks(project.id)
    return created.id


def test_nothing_is_written_before_confirmation(
    service: ProposalService, projects: ProjectRepository
) -> None:
    proposal = service.propose(NEW_PROJECT, Action(ActionKind.CREATE_PROJECT, {"title": "Orion"}))
    assert proposal.state is ProposalState.PENDING and projects.list_projects() == []
    service.reject(proposal.id)
    assert projects.list_projects() == [] and service.pending() == []
    with pytest.raises(StaleVersion):
        service.confirm(proposal.id)  # a rejected proposal stays rejected


def test_t_act_01_target_changed_blocks_write_and_creates_new_proposal(
    service: ProposalService, projects: ProjectRepository
) -> None:
    task_id = _orion_task(service, projects)
    target = f"task:{task_id}"
    change = STALE["proposal"]["action"]["set"]
    proposal = service.propose(target, Action(ActionKind.SET_TASK, change))
    # The task moves on before confirmation (fixture: status becomes in_progress).
    _apply(service, target, ActionKind.SET_TASK, status=STALE["task_before_execution"]["status"])

    result = service.confirm(proposal.id)

    task = projects.get_task(task_id)
    assert task is not None
    assert not result.applied and result.proposal.state is ProposalState.STALE
    assert task.due == STALE["task_at_proposal"]["due"]  # write blocked
    assert task.status is TaskStatus.IN_PROGRESS
    assert result.replacement is not None
    assert result.proposal.replaced_by == result.replacement.id
    assert result.replacement.target_version == task.version
    assert result.replacement.action.params == change
    assert service.confirm(result.replacement.id).applied  # new decision on the new version
    task = projects.get_task(task_id)
    assert task is not None and task.due == change["due"]


def test_target_removed_or_unknown(service: ProposalService) -> None:
    with pytest.raises(InvalidInput):
        service.propose("task:99", Action(ActionKind.SET_TASK, {"status": "done"}))
    with pytest.raises(InvalidInput):
        service.propose("note:1", Action(ActionKind.SET_TASK, {"status": "done"}))


@pytest.mark.parametrize(
    ("target", "kind", "params"),
    [
        (NEW_PROJECT, ActionKind.CREATE_PROJECT, {"title": "  "}),
        (NEW_PROJECT, ActionKind.ADD_TASK, {"title": "x"}),
        ("project:1", ActionKind.SET_PROJECT_STATUS, {"status": "deleted"}),
        ("task:1", ActionKind.SET_TASK, {"due": "next week"}),
        ("task:1", ActionKind.SET_TASK, {}),
    ],
)
def test_invalid_proposals_are_refused(
    service: ProposalService, target: str, kind: ActionKind, params: dict[str, object]
) -> None:
    with pytest.raises(InvalidInput):
        service.propose(target, Action(kind, params))


def test_irreversible_kinds_are_all_strong() -> None:
    # Since #38, sending, inviting, answering and deleting exist, but only as strong actions.
    risky = ("send", "invit", "delete", "remove", "respond", "forward", "meeting")
    for kind in ActionKind:
        if any(word in kind.value for word in risky):
            assert kind in STRONG_ACTIONS
    assert {
        ActionKind.MAIL_SEND,
        ActionKind.MAIL_DELETE,
        ActionKind.MEETING_INVITE,
        ActionKind.MEETING_RESPOND,
        ActionKind.EVENT_DELETE,
    } == STRONG_ACTIONS
