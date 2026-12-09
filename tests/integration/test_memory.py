"""Memory, user profile and conversation summaries (T-MEM-01, T-SUMM-01)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from tancrede.app.bootstrap import AppContext
from tancrede.domain.task_kind import TaskKind
from tancrede.persistence.conversation_repository import ConversationRepository
from tancrede.services.agent_service import CardKind
from tancrede.ui.presenters import agent_reply_html, describe_card
from tests.helpers_agent import ScriptedGateway, build_agent, say
from tests.helpers_app import open_app, write_config


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    yield context
    context.close()


def test_t_mem_01_facts_only_from_confirmed_cards_then_sent_as_data(ctx: AppContext) -> None:
    fact = "Préfère les réunions le matin"
    model = ScriptedGateway(
        [
            say("Je propose de le retenir.", ("propose_memory", {"text": fact})),
            say("Noté."),
            say("Je propose aussi.", ("propose_memory", {"text": "FICTIVE-SECRET poste"})),
        ]
    )
    agent = build_agent(ctx, model)
    [card] = agent.turn("Retiens que je préfère les réunions le matin").cards
    assert card.kind is CardKind.MEMORY and "/memoire" in describe_card(card, _none, _none)
    assert agent.turn("/memoire").facts == ()  # nothing stored before confirmation
    assert agent.decide(card, accept=True).status == "agent.card.memory_saved"
    agent.turn("Quand placer la revue ?")
    assert fact in model.calls[-1].prompt and "remember about them" in model.calls[-1].prompt
    assert agent.turn("Et ça ?").cards == ()  # labelled fact refused before any card

    listed = agent.turn("/memoire")
    assert [f.text for f in listed.facts] == [fact]
    assert f"1. {fact}" in agent_reply_html(listed)
    assert agent.turn("/memoire oublier 1").local == "commands.memory_forgotten"
    assert agent.turn("/memoire oublier 1").local == "commands.memory_unknown"
    assert agent.turn("/memoire oublier").local == "commands.bad_memory"
    assert "Rien pour l&#x27;instant" in agent_reply_html(agent.turn("/memoire"))


def _none(_: int) -> None:
    return None


def test_t_summ_01_older_messages_are_summarised(ctx: AppContext) -> None:
    model = ScriptedGateway([say(f"Réponse {n}.") for n in range(20)], summary="Résumé : Orion.")
    agent = build_agent(ctx, model)
    for n in range(13):
        agent.turn(f"Message {n}")
    summaries = [c for c in model.calls if c.task_kind is TaskKind.SUMMARIZE]
    assert len(summaries) == 1 and "Message 0" in summaries[0].prompt
    last = model.calls[-1]
    assert last.task_kind is TaskKind.AGENT and "Résumé : Orion." in last.prompt
    conversations = ConversationRepository(ctx.database)
    conversation = conversations.latest()
    assert conversation is not None
    assert conversations.summary(conversation)[0] == "Résumé : Orion."
    [forget] = agent.turn("/oublier").cards
    agent.decide(forget, accept=True)
    assert conversations.summary(conversation) == ("", 0)  # deleted with the conversation


def test_summary_failure_changes_nothing(ctx: AppContext) -> None:
    model = ScriptedGateway([say(f"R {n}.") for n in range(20)], summary="")
    agent = build_agent(ctx, model)
    for n in range(13):
        agent.turn(f"Message {n}")
    conversation = ConversationRepository(ctx.database).latest()
    assert conversation is not None
    assert ConversationRepository(ctx.database).summary(conversation) == ("", 0)
