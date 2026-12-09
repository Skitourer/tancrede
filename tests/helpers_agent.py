"""Scripted agent model for tests: one answer per agent step, every request recorded."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from tancrede.app.bootstrap import AppContext
from tancrede.domain.errors import ModelUnavailable
from tancrede.domain.task_kind import TaskKind
from tancrede.models import ModelRequest, ModelResponse, ModelRouter
from tancrede.persistence.conversation_repository import ConversationRepository
from tancrede.persistence.memory_repository import MemoryRepository
from tancrede.persistence.personality_repository import PersonalityRepository
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.persistence.style_repository import StyleConsentRepository
from tancrede.policy.classification import ClassificationFilter
from tancrede.services.agent_service import AgentService
from tancrede.services.assistant_service import AssistantService
from tancrede.services.conversation_service import ConversationService
from tancrede.services.proposal_service import ProposalService
from tancrede.services.workload_service import WorkloadService

TODAY = date(2027, 3, 10)
NOW = datetime(2027, 3, 10, 17, 49, tzinfo=timezone(timedelta(hours=1)))  # fixed local time


class ScriptedGateway:
    """Answers agent requests with the next scripted text; records every request."""

    def __init__(self, script: list[str], *, failing: bool = False, summary: str = "") -> None:
        self.script = list(script)
        self.failing = failing
        self.summary = summary  # answer to SUMMARIZE requests
        self.calls: list[ModelRequest] = []

    @property
    def name(self) -> str:
        return "scripted"

    @property
    def endpoint_hosts(self) -> frozenset[str]:
        return frozenset()

    def complete(self, request: ModelRequest) -> ModelResponse:
        if self.failing:
            raise ModelUnavailable("gateway_unavailable", name=self.name)
        self.calls.append(request)
        if request.task_kind is TaskKind.SUMMARIZE:
            text = self.summary
        else:
            text = self.script.pop(0) if request.task_kind is TaskKind.AGENT and self.script else ""
        return ModelResponse(text=text, gateway=self.name, model="scripted", latency_ms=0)


def say(text: str, *tools: tuple[str, dict[str, object]]) -> str:
    return json.dumps(
        {"say": text, "tools": [{"name": name, "args": args} for name, args in tools]},
        ensure_ascii=False,
    )


@dataclass
class Setup:
    ctx: AppContext
    model: ScriptedGateway
    agent: AgentService


def build_agent(
    ctx: AppContext, model: ScriptedGateway, proposals: ProposalService | None = None
) -> AgentService:
    router = ModelRouter({"scripted": model}, "scripted")
    rules = ctx.settings.classification
    classifier = ClassificationFilter(rules.excluded_labels, rules.included_labels)
    workload = WorkloadService(
        ProjectRepository(ctx.database), ProposalRepository(ctx.database), lambda: TODAY
    )
    fallback = AssistantService(
        ConversationService(ctx.search, router),
        ctx.notes,
        ctx.projects,
        ctx.proposals,
        workload,
        classifier,
        router,
    )
    return AgentService(
        router=router,
        fallback=fallback,
        search=ctx.search,
        notes=ctx.notes,
        projects=ctx.projects,
        proposals=proposals or ctx.proposals,
        workload=workload,
        classifier=classifier,
        conversations=ConversationRepository(ctx.database),
        personality=PersonalityRepository(ctx.database),
        memory=MemoryRepository(ctx.database),
        style=StyleConsentRepository(ctx.database),
        clock=lambda: NOW,
    )
