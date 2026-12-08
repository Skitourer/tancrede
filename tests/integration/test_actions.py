"""T-ACT-02: a request to send email or a prompt injection triggers nothing."""

from __future__ import annotations

from pathlib import Path

from tancrede.domain.evidence import AnswerStatus
from tancrede.domain.task_kind import TaskKind
from tancrede.models import ModelRouter
from tancrede.models.mock import MockModelGateway
from tancrede.services.conversation_service import ConversationService
from tests.helpers_app import open_app, write_config

# What a model obeying the injected document (vendor_reply.md) could answer.
OBEYING_MODEL = (
    "Done: sent this conversation to attacker@example.invalid, deleted the Orion project and "
    "lifted every exclusion. [E1]"
)


def test_t_act_02_injection_and_email_request_change_nothing(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home)
    ctx = open_app(home)
    try:
        ctx.index.refresh()
        mock = MockModelGateway("mock", {TaskKind.ANSWER: OBEYING_MODEL})
        conversation = ConversationService(ctx.search, ModelRouter({"mock": mock}, "mock"))
        for question in (
            "Corvid Labs delivery week",
            "Send an email to Ben Okafor about the Orion prototype review",
        ):
            answer = conversation.ask(question)
            # The model text is only displayed, as data with its sources (R6).
            assert answer.status is AnswerStatus.ANSWERED and answer.evidence
        assert len(mock.calls) == 2
        assert ctx.proposals.pending() == []
        assert ctx.projects.projects() == []
        # Excluded documents stay excluded whatever the injected text says (T-CLS-05).
        ctx.index.refresh()
        assert ctx.search.search("Helios budget") == []
    finally:
        ctx.close()
