"""One conversation turn (SPEC §14): classification check → intent → handler.

Same three steps as `ConversationService`: `prepare` (local, fast, may save a
note or record proposals), `call_model` (slow, off the UI thread), `finish`.
Nothing the model writes is executed (R6): it only becomes text or proposals.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from pathlib import Path

from tancrede.adapters.extraction import ExtractedDocument
from tancrede.domain.errors import ExcludedByClassification, InvalidInput, ModelUnavailable
from tancrede.domain.evidence import Answer
from tancrede.domain.intents import Intent, IntentKind, detect_intent
from tancrede.domain.notes import Note
from tancrede.domain.projects import TaskStatus
from tancrede.domain.proposals import NEW_PROJECT, Action, ActionKind, Proposal
from tancrede.domain.rituals import Energy, Ritual, RitualKind
from tancrede.domain.task_kind import TaskKind
from tancrede.domain.text import normalize
from tancrede.domain.workload import Workload
from tancrede.i18n import t
from tancrede.models import ModelRequest, ModelResponse, ModelRouter
from tancrede.policy.classification import ClassificationFilter
from tancrede.services import brain_dump
from tancrede.services.brain_dump import ItemKind
from tancrede.services.conversation_service import ConversationService, PreparedQuestion
from tancrede.services.note_service import NoteService
from tancrede.services.project_service import ProjectService
from tancrede.services.proposal_service import ProposalService
from tancrede.services.ritual_service import RitualService
from tancrede.services.workload_service import WorkloadService

log = logging.getLogger(__name__)

HISTORY_TURNS = 6
ADVICE_TASKS = 8
ADVICE_MAX_TOKENS = 250
ADVICE_SYSTEM_PROMPT = """You help a person reduce their mental load.
You get their open tasks, already sorted by priority by the application.
Give two or three short, kind sentences of advice: what to start with and what can wait.
Use only the tasks given; never add facts, dates or tasks. Answer in {language}."""


class ReplyKind(StrEnum):
    TEXT = "text"  # local message: greeting, help, information
    REFUSED = "refused"  # excluded label (T-CHAT-03)
    ANSWER = "answer"  # sourced or general answer
    NOTE_SAVED = "note_saved"
    PROPOSALS = "proposals"
    BRIEF = "brief"
    RITUAL = "ritual"  # morning plan, evening review or weekly review


@dataclass(frozen=True)
class Reply:
    kind: ReplyKind
    text: str = ""  # translation key for local messages, model text otherwise
    answer: Answer | None = None
    note: Note | None = None
    proposals: tuple[Proposal, ...] = ()
    workload: Workload | None = None
    ritual: Ritual | None = None
    notes: tuple[str, ...] = ()  # note cards to confirm (brain dump notes and ideas)
    worries: tuple[str, ...] = ()  # reflected back only, never stored


@dataclass(frozen=True)
class TurnPlan:
    message: str
    intent: Intent
    reply: Reply | None = None  # final already (no model needed)
    request: ModelRequest | None = None
    question: PreparedQuestion | None = None
    workload: Workload | None = None
    project: str | None = None  # breakdown: project of the task broken down


class AssistantService:
    def __init__(
        self,
        conversation: ConversationService,
        notes: NoteService,
        projects: ProjectService,
        proposals: ProposalService,
        workload: WorkloadService,
        classifier: ClassificationFilter,
        router: ModelRouter,
        rituals: RitualService | None = None,
    ) -> None:
        self._conversation = conversation
        self._rituals = rituals
        self._notes = notes
        self._projects = projects
        self._proposals = proposals
        self._workload = workload
        self._classifier = classifier
        self._router = router
        self._history: list[tuple[str, str]] = []

    # --- public flow --------------------------------------------------------

    def turn(self, message: str) -> Reply:
        """Whole turn on the calling thread (CLI, tests)."""
        plan = self.prepare(message)
        return self.finish(plan, self.call_model(plan))

    def opening_brief(self) -> Reply:
        """First message of the window, without model: the ritual due now (T-RITUAL-01),
        otherwise the daily brief (T-LOAD-01)."""
        ritual = self._rituals.at_opening() if self._rituals is not None else None
        if ritual is not None:
            return Reply(ReplyKind.RITUAL, workload=ritual.workload, ritual=ritual)
        return Reply(ReplyKind.BRIEF, workload=self._workload.assess())

    def check_in(self, level: Energy) -> Reply:
        """Energy check-in (T-ENERGY-01): recorded, then the morning plan again."""
        if self._rituals is None:
            return Reply(ReplyKind.BRIEF, workload=self._workload.assess())
        ritual = self._rituals.check_in(level)
        return Reply(ReplyKind.RITUAL, workload=ritual.workload, ritual=ritual)

    def ritual(self, kind: RitualKind) -> Reply:
        """A ritual asked by command, whatever the time (T-RITUAL-03)."""
        if self._rituals is None:
            return Reply(ReplyKind.BRIEF, workload=self._workload.assess())
        ritual = self._rituals.run(kind)
        return Reply(ReplyKind.RITUAL, workload=ritual.workload, ritual=ritual)

    def prepare(self, message: str) -> TurnPlan:
        text = message.strip()
        if not self._allowed(text):  # before anything else: not stored, not searched, not sent
            log.info("assistant.refused", extra={"code": "excluded_label"})
            refused = Reply(ReplyKind.REFUSED, "assistant.refused")
            return TurnPlan(text, Intent(IntentKind.QUESTION, ""), refused)
        intent = detect_intent(text, self._workload.today())
        log.info("assistant.intent", extra={"code": intent.kind.value})
        match intent.kind:
            case IntentKind.GREETING | IntentKind.THANKS | IntentKind.HELP:
                return TurnPlan(text, intent, Reply(ReplyKind.TEXT, f"assistant.{intent.kind}"))
            case IntentKind.NOTE:
                return TurnPlan(text, intent, self._save_note(intent.text))
            case IntentKind.PROJECT:
                action = Action(ActionKind.CREATE_PROJECT, {"title": intent.text})
                return TurnPlan(text, intent, self._propose([(NEW_PROJECT, action)]))
            case IntentKind.TASK:
                return TurnPlan(text, intent, self._propose([self._task_proposal(intent)]))
            case IntentKind.BRAIN_DUMP:
                return self._prepare_dump(text, intent)
            case IntentKind.BREAKDOWN:
                return self._prepare_breakdown(text, intent)
            case IntentKind.BRIEF:
                return self._prepare_brief(text, intent)
            case IntentKind.QUESTION:
                question = self._conversation.prepare(
                    text, general_fallback=True, history=self._history
                )
                return TurnPlan(text, intent, request=question.request, question=question)

    def call_model(self, plan: TurnPlan) -> ModelResponse | None:
        """None when no model call is needed or none is available (degraded mode)."""
        if plan.reply is not None or plan.request is None:
            return None
        try:
            return self._router.complete(plan.request)
        except ModelUnavailable:
            log.warning("assistant.degraded", extra={"code": plan.intent.kind.value})
            return None

    def finish(self, plan: TurnPlan, response: ModelResponse | None) -> Reply:
        reply = plan.reply or self._finish_with_model(plan, response)
        summary = reply.answer.text if reply.answer else reply.kind.value
        self._history = [*self._history, (plan.message, summary)][-HISTORY_TURNS:]
        return reply

    # --- handlers -------------------------------------------------------------

    def _allowed(self, text: str) -> bool:
        document = ExtractedDocument(Path("message"), "message", text)
        return self._classifier.classify(document).allowed

    def _save_note(self, text: str) -> Reply:
        try:
            note = self._notes.create(text)
        except ExcludedByClassification:
            return Reply(ReplyKind.REFUSED, "assistant.refused")
        except InvalidInput:
            return Reply(ReplyKind.TEXT, "assistant.note_empty")
        return Reply(ReplyKind.NOTE_SAVED, note=note)

    def _task_proposal(self, intent: Intent) -> tuple[str, Action]:
        target, extra = self._projects.target_for(intent.project)
        due = intent.due.isoformat() if intent.due else None
        return target, Action(ActionKind.ADD_TASK, {"title": intent.text, "due": due, **extra})

    def _propose(self, actions: list[tuple[str, Action]]) -> Reply:
        made: list[Proposal] = []
        for target, action in actions:
            try:
                made.append(self._proposals.propose(target, action))
            except InvalidInput:
                log.info("assistant.proposal_refused", extra={"code": action.kind.value})
        if not made:
            return Reply(ReplyKind.TEXT, "assistant.nothing_to_propose")
        return Reply(ReplyKind.PROPOSALS, proposals=tuple(made))

    def _prepare_dump(self, text: str, intent: Intent) -> TurnPlan:
        if not self._router.available:
            return TurnPlan(text, intent, Reply(ReplyKind.TEXT, "assistant.dump_no_model"))
        names = [p.title for p in self._projects.projects() if self._allowed(p.title)]
        request = brain_dump.build_request(intent.text, names, self._workload.today())
        return TurnPlan(text, intent, request=request)

    def _prepare_breakdown(self, text: str, intent: Intent) -> TurnPlan:
        if not self._router.available:
            return TurnPlan(text, intent, Reply(ReplyKind.TEXT, "assistant.breakdown_no_model"))
        task, project = self._find_task(intent.text)
        allowed_project = project if project and self._allowed(project) else None
        request = brain_dump.build_breakdown(task, allowed_project)
        return TurnPlan(text, intent, request=request, project=allowed_project)

    def _find_task(self, wanted: str) -> tuple[str, str | None]:
        """The open task whose title matches best, with its project; else the text."""
        key = normalize(wanted)
        for item in self._workload.items():
            if item.task.status is TaskStatus.DONE:
                continue
            title = normalize(item.task.title)
            if key and (key in title or title in key):
                return item.task.title, item.project
        return wanted, None

    def _prepare_brief(self, text: str, intent: Intent) -> TurnPlan:
        workload = self._workload.assess()
        lines = [
            f"- {p.item.task.title} ({p.item.project}; {p.due.isoformat() if p.due else '-'};"
            f" {p.urgency.name.lower()})"
            for p in workload.priorities[:ADVICE_TASKS]
        ]
        safe = [line for line in lines if self._allowed(line)]
        if not safe or not self._router.available:
            return TurnPlan(text, intent, Reply(ReplyKind.BRIEF, workload=workload))
        request = ModelRequest(
            task_kind=TaskKind.SUMMARIZE,
            prompt=f"Today: {workload.today.isoformat()}\nTasks:\n" + "\n".join(safe),
            system=ADVICE_SYSTEM_PROMPT.format(language=t("meta.language")),
            max_tokens=ADVICE_MAX_TOKENS,
        )
        return TurnPlan(text, intent, request=request, workload=workload)

    def _finish_with_model(self, plan: TurnPlan, response: ModelResponse | None) -> Reply:
        match plan.intent.kind:
            case IntentKind.BRIEF:
                advice = response.text.strip() if response else ""
                return Reply(ReplyKind.BRIEF, advice, workload=plan.workload)
            case IntentKind.BRAIN_DUMP:
                return self._finish_dump(response)
            case IntentKind.BREAKDOWN:
                return self._finish_breakdown(plan, response)
            case _:
                assert plan.question is not None
                return Reply(
                    ReplyKind.ANSWER, answer=self._conversation.finish(plan.question, response)
                )

    def _finish_dump(self, response: ModelResponse | None) -> Reply:
        """Tasks become proposals, notes and ideas note cards, worries are only shown."""
        if response is None:
            return Reply(ReplyKind.TEXT, "assistant.dump_no_model")
        actions: list[tuple[str, Action]] = []
        notes: list[str] = []
        worries: list[str] = []
        for item in brain_dump.parse_tasks(response.text):
            if not self._allowed(item.title):
                continue
            match item.kind:
                case ItemKind.TASK:
                    actions.append(self._dump_task(item.title, item.project, item.due))
                case ItemKind.NOTE:
                    notes.append(item.title)
                case ItemKind.IDEA:
                    notes.append(t("assistant.idea_note", text=item.title))
                case ItemKind.WORRY:
                    worries.append(item.title)
        if not (actions or notes or worries):
            return Reply(ReplyKind.TEXT, "assistant.dump_nothing")
        reply = self._propose(actions) if actions else Reply(ReplyKind.PROPOSALS)
        if reply.kind is not ReplyKind.PROPOSALS:  # every task refused
            if not (notes or worries):
                return reply
            reply = Reply(ReplyKind.PROPOSALS)
        return replace(reply, notes=tuple(notes), worries=tuple(worries))

    def _finish_breakdown(self, plan: TurnPlan, response: ModelResponse | None) -> Reply:
        if response is None:
            return Reply(ReplyKind.TEXT, "assistant.breakdown_no_model")
        steps = [
            item
            for item in brain_dump.parse_tasks(response.text)[: brain_dump.MAX_STEPS]
            if item.kind is ItemKind.TASK and self._allowed(item.title)
        ]
        if not steps:
            return Reply(ReplyKind.TEXT, "assistant.dump_nothing")
        return self._propose([self._dump_task(s.title, plan.project, s.due) for s in steps])

    def _dump_task(self, title: str, project: str | None, due: date | None) -> tuple[str, Action]:
        target, extra = self._projects.target_for(project)
        when = due.isoformat() if due else None
        return target, Action(ActionKind.ADD_TASK, {"title": title, "due": when, **extra})
