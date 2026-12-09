"""T-STYLE-01: style learning only after consent; hypotheses as cards; nothing reused
without confirmation."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from tancrede.app.bootstrap import AppContext
from tancrede.domain.personality import Dimension
from tancrede.i18n import t
from tancrede.persistence.personality_repository import PersonalityRepository
from tancrede.persistence.style_repository import StyleConsentRepository
from tancrede.services.agent_service import STYLE_PROTOCOL, CardKind
from tancrede.services.chat_commands import CommandKind, parse_command
from tancrede.ui.presenters import describe_card
from tests.helpers_agent import ScriptedGateway, build_agent, say
from tests.helpers_app import open_app, write_config

Call = tuple[str, dict[str, object]]
HYPOTHESIS: Call = (
    "propose_style",
    {"dimension": "concision", "value": "bref", "reason": "Vos messages font une ligne."},
)


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    yield context
    context.close()


def test_t_style_01_no_hypothesis_without_consent(ctx: AppContext) -> None:
    model = ScriptedGateway([say("Voilà.", HYPOTHESIS)])
    agent = build_agent(ctx, model)
    assert agent.turn("/apprendre").local == "commands.style_off_state"
    reply = agent.turn("Ok. Suite ?")
    assert reply.cards == ()  # the tool is not offered: the call is dropped
    system = model.calls[0].system or ""
    assert "propose_style" not in system and STYLE_PROTOCOL not in system


def test_t_style_01_after_consent_hypotheses_are_cards_to_confirm(ctx: AppContext) -> None:
    model = ScriptedGateway([say("Je note que vous écrivez court.", HYPOTHESIS)])
    agent = build_agent(ctx, model)
    assert agent.turn("/apprendre oui").local == "commands.style_on"
    [card] = agent.turn("Ok. Suite ?").cards
    assert "propose_style" in (model.calls[0].system or "")
    assert (card.kind, card.dimension, card.value, card.source) == (
        CardKind.PERSONALITY,
        Dimension.CONCISION,
        "brief",
        "style",
    )
    assert "Vos messages font une ligne." in describe_card(card, lambda _: None, lambda _: None)
    assert agent.profile().concision == "balanced"  # nothing applied yet
    agent.decide(card, accept=False)
    assert agent.profile().concision == "balanced"
    agent.decide(card, accept=True)
    latest = PersonalityRepository(ctx.database).history(1)[0]
    assert (latest.profile.concision, latest.source) == ("brief", "style")


def test_hypothesis_already_true_or_invalid_gives_no_card(ctx: AppContext) -> None:
    StyleConsentRepository(ctx.database).set(True)
    same: Call = ("propose_style", {"dimension": "concision", "value": "balanced", "reason": "x"})
    unknown: Call = ("propose_style", {"dimension": "humeur", "value": "gai", "reason": "x"})
    agent = build_agent(ctx, ScriptedGateway([say("Rien.", same, unknown)]))
    assert agent.turn("Bonjour").cards == ()


def test_consent_can_be_withdrawn_and_is_kept(ctx: AppContext) -> None:
    agent = build_agent(ctx, ScriptedGateway([]))
    agent.turn("/apprendre oui")
    assert StyleConsentRepository(ctx.database).granted()
    assert agent.turn("/apprendre").local == "commands.style_on_state"
    assert agent.turn("/apprendre non").local == "commands.style_off"
    assert not StyleConsentRepository(ctx.database).granted()


@pytest.mark.parametrize(
    ("text", "value"),
    [("/apprendre", None), ("/apprendre oui", True), ("/apprendre non", False)],
)
def test_style_command_parsing(text: str, value: bool | None) -> None:
    command = parse_command(text)
    assert command is not None and (command.kind, command.value) == (CommandKind.STYLE, value)


def test_bad_style_command_explains_the_usage() -> None:
    command = parse_command("/apprendre peut-être")
    assert command is not None and command.error == "commands.bad_style"
    assert "/apprendre oui" in t("commands.bad_style")
