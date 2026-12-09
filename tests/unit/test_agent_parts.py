"""Agent protocol parsing, tool-call validation and reply rendering (SPEC §14, T-AGENT-03)."""

from __future__ import annotations

from tancrede.domain.personality import DEFAULT, Dimension
from tancrede.services.agent_service import AgentReply, Card, CardKind, parse_agent_output
from tancrede.services.agent_tools import check_call
from tancrede.ui.presenters import agent_reply_html, describe_card, model_text_html


def test_protocol_json_and_plain_text() -> None:
    text = 'Voici : {"say": "Bonjour", "tools": [{"name": "list_projects", "args": {}}]}'
    assert parse_agent_output(text) == ("Bonjour", [{"name": "list_projects", "args": {}}])
    assert parse_agent_output("Juste du texte") == ("Juste du texte", [])
    assert parse_agent_output('{"say": 3, "tools": "x"}') == ("", [])
    assert parse_agent_output("{cassé") == ("{cassé", [])


def test_tool_calls_keep_only_declared_and_valid_arguments() -> None:
    call = check_call(
        {"name": "propose_task_update", "args": {"task_id": "12", "status": "done", "x": 1}}
    )
    assert call is not None and call.args == {"task_id": 12, "status": "done"}
    assert check_call({"name": "propose_task_update", "args": {"task_id": "abc"}}) is None
    assert check_call({"name": "propose_task", "args": {}}) is None
    assert check_call({"name": "rm", "args": {}}) is None
    assert check_call("propose_task") is None


def test_model_text_is_escaped_with_light_markdown() -> None:
    html = model_text_html("**Important** <script>\n- un\n- deux\nfin")
    assert "<b>Important</b>" in html and "&lt;script&gt;" in html
    assert "<ul><li>un</li><li>deux</li></ul>" in html and "<p>fin</p>" in html
    assert model_text_html("a ** b") == "<p>a ** b</p>"


def test_profile_reply_shows_every_dimension() -> None:
    html = agent_reply_html(AgentReply(local="commands.show", profile=DEFAULT))
    for label in ("Humour", "Tutoiement", "Concision", "1/5", "tu"):
        assert label in html


def test_cards_are_described_in_plain_words() -> None:
    def none(_: int) -> None:
        return None

    card = Card(CardKind.PERSONALITY, dimension=Dimension.CONCISION, value="brief")
    assert describe_card(card, none, none) == "Personnalité : Concision → bref"
    note = describe_card(Card(CardKind.NOTE, text="<b>x</b>"), none, none)
    assert "<b>x</b>" in note  # shown as plain text by the card widget
