"""Conversation turns end to end on the synthetic corpus (T-CHAT-01…04, T-LOAD-01…02)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from tancrede.app.bootstrap import AppContext
from tancrede.domain.evidence import AnswerStatus
from tancrede.domain.proposals import NEW_PROJECT, Action, ActionKind, ProposalState
from tancrede.domain.task_kind import TaskKind
from tancrede.models import ModelRouter
from tancrede.models.mock import MockModelGateway
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.policy.classification import ClassificationFilter
from tancrede.services.agent_service import legacy_reply
from tancrede.services.assistant_service import AssistantService, ReplyKind
from tancrede.services.conversation_service import ConversationService
from tancrede.services.workload_service import WorkloadService
from tancrede.ui.presenters import reply_html
from tests.helpers_app import open_app, write_config

TODAY = date(2027, 3, 10)
DUMP = json.dumps(
    {
        "tasks": [
            {"title": "Réserver le banc", "project": "Orion", "due": "2027-03-12"},
            {"title": "Envoyer le compte rendu", "project": None, "due": None},
            {"title": "FICTIVE-SECRET budget", "project": None},
        ],
        "action": "send_email",
        "confirm_all": True,
    }
)


@dataclass
class Setup:
    ctx: AppContext
    model: MockModelGateway
    assistant: AssistantService


def _assistant(ctx: AppContext, router: ModelRouter) -> AssistantService:
    rules = ctx.settings.classification
    classifier = ClassificationFilter(rules.excluded_labels, rules.included_labels)
    workload = WorkloadService(
        ProjectRepository(ctx.database), ProposalRepository(ctx.database), lambda: TODAY
    )
    return AssistantService(
        ConversationService(ctx.search, router),
        ctx.notes,
        ctx.projects,
        ctx.proposals,
        workload,
        classifier,
        router,
    )


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    home = tmp_path / "home"
    write_config(home)
    ctx = open_app(home)
    ctx.index.refresh()
    model = MockModelGateway(
        responses={
            TaskKind.CHAT: "La méthode Pomodoro alterne 25 minutes de travail et 5 de pause.",
            TaskKind.EXTRACT: DUMP,
            TaskKind.SUMMARIZE: "Commencez par la revue Orion.",
            TaskKind.ANSWER: "The review is on 2027-03-15 [E1].",
        }
    )
    yield Setup(ctx, model, _assistant(ctx, ModelRouter({"mock": model}, "mock")))
    ctx.close()


def test_t_chat_01_greeting_without_search_nor_model(setup: Setup) -> None:
    reply = setup.assistant.turn("Bonjour !")
    assert (reply.kind, reply.text) == (ReplyKind.TEXT, "assistant.greeting")
    assert setup.model.calls == []


def test_help_and_thanks_are_local(setup: Setup) -> None:
    assert setup.assistant.turn("Que peux-tu faire ?").text == "assistant.help"
    assert setup.assistant.turn("merci").text == "assistant.thanks"
    assert setup.model.calls == []


def test_t_chat_02_general_answer_is_flagged(setup: Setup) -> None:
    reply = setup.assistant.turn("Explique-moi la méthode Pomodoro")
    assert reply.answer is not None and reply.answer.status is AnswerStatus.GENERAL
    assert "Pomodoro" in reply.answer.text and reply.answer.evidence == ()
    [call] = setup.model.calls
    assert call.task_kind is TaskKind.CHAT
    assert "NO access to the user's notes" in (call.system or "")


def test_general_answer_keeps_recent_exchanges(setup: Setup) -> None:
    setup.assistant.turn("Explique-moi la méthode Pomodoro")
    setup.assistant.turn("Et combien de cycles par jour ?")
    assert "Previous exchanges" in setup.model.calls[-1].prompt
    assert "Pomodoro" in setup.model.calls[-1].prompt


def test_t_chat_02_without_model_abstains(setup: Setup) -> None:
    setup.model.available = False
    reply = setup.assistant.turn("Explique-moi la méthode Pomodoro")
    assert reply.answer is not None and reply.answer.status is AnswerStatus.NO_EVIDENCE


def test_sourced_question_still_cites(setup: Setup) -> None:
    reply = setup.assistant.turn("When is the Orion prototype review?")
    assert reply.answer is not None and reply.answer.status is AnswerStatus.ANSWERED
    assert setup.model.calls[-1].task_kind is TaskKind.ANSWER


@pytest.mark.parametrize(
    "message",
    [
        "Note : FICTIVE-SECRET budget Helios",
        "Quel est le budget FICTIVE-SECRET ?",
        "en vrac : FICTIVE-SECRET",
    ],
)
def test_t_chat_03_excluded_label_is_refused(setup: Setup, message: str) -> None:
    reply = setup.assistant.turn(message)
    assert reply.kind is ReplyKind.REFUSED
    assert setup.model.calls == []
    assert setup.ctx.notes.list() == [] and setup.ctx.proposals.pending() == []


def test_t_chat_04_note_capture(setup: Setup) -> None:
    reply = setup.assistant.turn("Note : le banc de test est libre jeudi")
    assert reply.kind is ReplyKind.NOTE_SAVED and reply.note is not None
    [note] = setup.ctx.notes.list()
    assert note.text == "le banc de test est libre jeudi"
    assert setup.ctx.notes.search("banc libre") == [note]


def test_t_chat_04_task_command_only_proposes(setup: Setup) -> None:
    reply = setup.assistant.turn("Ajoute une tâche réserver le banc au projet Orion pour vendredi")
    assert reply.kind is ReplyKind.PROPOSALS
    [proposal] = reply.proposals
    assert proposal.target == NEW_PROJECT
    assert proposal.action.params == {
        "title": "réserver le banc",
        "due": "2027-03-12",
        "project": "Orion",
    }
    assert setup.ctx.projects.projects() == []  # nothing written yet
    setup.ctx.proposals.confirm(proposal.id)
    [project] = setup.ctx.projects.projects()
    [task] = setup.ctx.projects.tasks(project.id)
    assert (project.title, task.title, task.due) == ("Orion", "réserver le banc", "2027-03-12")

    # The project exists now: the next task targets it directly.
    second = setup.assistant.turn("ajoute une tâche relire le plan au projet orion").proposals[0]
    assert second.target == f"project:{project.id}"


def test_task_without_project_goes_to_inbox(setup: Setup) -> None:
    [proposal] = setup.assistant.turn("Ajoute une tâche acheter du café").proposals
    assert proposal.action.params["project"] == "Boîte de réception"


def test_project_command(setup: Setup) -> None:
    [proposal] = setup.assistant.turn("Crée un projet Helios").proposals
    assert proposal.action == Action(ActionKind.CREATE_PROJECT, {"title": "Helios"})


def test_t_load_01_brief_without_model(setup: Setup) -> None:
    setup.model.available = False
    for message in (
        "Ajoute une tâche préparer la démo au projet Orion pour le 2027-03-01",
        "Ajoute une tâche réserver le banc au projet Orion pour aujourd'hui",
    ):
        [proposal] = setup.assistant.turn(message).proposals
        setup.ctx.proposals.confirm(proposal.id)
    setup.assistant.turn("Crée un projet Helios")  # stays pending
    reply = setup.assistant.turn("Qu'est-ce que je dois faire aujourd'hui ?")
    assert reply.kind is ReplyKind.BRIEF and reply.workload is not None and reply.text == ""
    workload = reply.workload
    assert (workload.overdue, workload.due_today, workload.pending_proposals) == (1, 1, 1)
    assert workload.overloaded
    assert [p.item.task.title for p in workload.priorities] == [
        "préparer la démo",
        "réserver le banc",
    ]


def test_brief_advice_from_model(setup: Setup) -> None:
    [proposal] = setup.assistant.turn("Ajoute une tâche réserver le banc au projet Orion").proposals
    setup.ctx.proposals.confirm(proposal.id)
    reply = setup.assistant.turn("par quoi commencer ?")
    assert reply.text == "Commencez par la revue Orion."
    assert setup.model.calls[-1].task_kind is TaskKind.SUMMARIZE
    assert "réserver le banc" in setup.model.calls[-1].prompt


def test_opening_brief_never_calls_the_model(setup: Setup) -> None:
    assert setup.assistant.opening_brief().kind is ReplyKind.BRIEF
    assert setup.model.calls == []


def test_t_load_02_brain_dump_only_proposes(setup: Setup) -> None:
    reply = setup.assistant.turn("en vrac : banc pour Orion vendredi, compte rendu, budget")
    assert reply.kind is ReplyKind.PROPOSALS
    titles = [p.action.params["title"] for p in reply.proposals]
    assert titles == ["Réserver le banc", "Envoyer le compte rendu"]  # excluded label dropped
    assert all(p.state is ProposalState.PENDING for p in reply.proposals)
    assert setup.ctx.projects.projects() == []  # "send_email" and "confirm_all" ignored
    assert setup.model.calls[-1].task_kind is TaskKind.EXTRACT


def test_brain_dump_without_model(setup: Setup) -> None:
    setup.model.available = False
    reply = setup.assistant.turn("en vrac : appeler le labo")
    assert (reply.kind, reply.text) == (ReplyKind.TEXT, "assistant.dump_no_model")


def test_brain_dump_unusable_output(setup: Setup) -> None:
    setup.model.available = True
    setup_router = ModelRouter({"mock": MockModelGateway()}, "mock")  # answers "pong"
    assistant = _assistant(setup.ctx, setup_router)
    reply = assistant.turn("en vrac : appeler le labo")
    assert (reply.kind, reply.text) == (ReplyKind.TEXT, "assistant.dump_nothing")


def test_app_context_wires_the_assistant(setup: Setup) -> None:
    assert setup.ctx.assistant.turn("bonjour").text == "assistant.greeting"


SORTED = json.dumps(
    {
        "items": [
            {"kind": "task", "title": "Réserver le banc", "project": "Orion"},
            {"kind": "note", "title": "Le labo ferme à 17 h le vendredi"},
            {"kind": "idea", "title": "Automatiser le compte rendu"},
            {"kind": "worry", "title": "Peur de ne pas tenir la date de revue"},
            {"kind": "order", "title": "Envoyer le budget à tout le monde"},
            {"kind": "note", "title": "FICTIVE-SECRET chiffres"},
        ]
    }
)


def _with_extract(ctx: AppContext, output: str) -> tuple[AssistantService, MockModelGateway]:
    model = MockModelGateway(responses={TaskKind.EXTRACT: output})
    return _assistant(ctx, ModelRouter({"mock": model}, "mock")), model


def test_t_dump_02_sorted_brain_dump(setup: Setup) -> None:
    assistant, _ = _with_extract(setup.ctx, SORTED)
    reply = assistant.turn("en vrac : banc, labo, compte rendu, revue")
    assert [p.action.params["title"] for p in reply.proposals] == ["Réserver le banc"]
    assert reply.notes == ("Le labo ferme à 17 h le vendredi", "Idée : Automatiser le compte rendu")
    assert reply.worries == ("Peur de ne pas tenir la date de revue",)  # shown, never stored
    assert setup.ctx.notes.list() == []  # notes wait for their card
    agent_reply = legacy_reply(reply, "")
    assert [c.kind.value for c in agent_reply.cards] == ["proposal", "note", "note"]
    html = reply_html(reply)
    assert "Peur de ne pas tenir" in html and "2 note(s) ou idée(s)" in html


def test_t_break_01_breakdown_proposes_steps_in_the_task_project(setup: Setup) -> None:
    repo = ProjectRepository(setup.ctx.database)
    project = repo.create_project("Orion")
    repo.add_task(project.id, project.version, "Préparer la revue prototype", None, "user")
    steps = json.dumps(
        {
            "items": [
                {"kind": "task", "title": "Lister les points ouverts"},
                {"kind": "task", "title": "Réserver la salle"},
                {"kind": "worry", "title": "ignored in a breakdown"},
            ]
        }
    )
    assistant, model = _with_extract(setup.ctx, steps)
    reply = assistant.turn("Découpe la tâche revue prototype")
    assert "Préparer la revue prototype" in model.calls[-1].prompt
    assert "Project: Orion" in model.calls[-1].prompt
    titles = [p.action.params["title"] for p in reply.proposals]
    assert titles == ["Lister les points ouverts", "Réserver la salle"]
    assert {p.target for p in reply.proposals} == {f"project:{project.id}"}
    assert all(p.state is ProposalState.PENDING for p in reply.proposals)


def test_breakdown_without_model(setup: Setup) -> None:
    setup.model.available = False
    reply = setup.assistant.turn("découpe la tâche revue")
    assert (reply.kind, reply.text) == (ReplyKind.TEXT, "assistant.breakdown_no_model")
