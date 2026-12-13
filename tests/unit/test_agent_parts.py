"""Agent protocol parsing, tool-call validation and reply rendering (SPEC §14, T-AGENT-03)."""

from __future__ import annotations

from datetime import datetime

from tancrede.domain.personality import DEFAULT, Dimension
from tancrede.domain.proposals import ActionKind
from tancrede.services.agent_service import (
    AgentReply,
    Card,
    CardKind,
    parse_agent_output,
    personality_catalogue,
)
from tancrede.services.agent_tools import check_call
from tancrede.ui.presenters import (
    Theme,
    agent_reply_html,
    describe_card,
    message_time,
    model_text_html,
    outlook_action_text,
    themed_html,
)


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


def test_model_text_renders_italic_without_stars() -> None:
    html = model_text_html("Voici la **Tâche 4** : *« Revue Orion »*\n* *Statut* : à faire")
    assert "<b>Tâche 4</b> : <i>« Revue Orion »</i>" in html
    assert "<li><i>Statut</i> : à faire</li>" in html
    assert "*" not in html


def test_model_text_keeps_stars_that_are_not_italic() -> None:
    assert model_text_html("3 * 4 = 12") == "<p>3 * 4 = 12</p>"
    assert model_text_html("a*b*c") == "<p>a*b*c</p>"
    assert model_text_html("*ouvert") == "<p>*ouvert</p>"


def test_model_text_headings_numbered_lists_code_and_commands() -> None:
    html = model_text_html("## Plan\n1. un\n2. deux\nTapez `x **y**` ou /aide le 09/12/2026")
    assert html.startswith("<h3>Plan</h3><ol><li>un</li><li>deux</li></ol>")
    assert "<code>x **y**</code>" in html and "<code>/aide</code>" in html
    assert "09/12/2026" in html and "<code>/12" not in html


def test_themed_html_colours_headings_and_code() -> None:
    html = themed_html(
        "<h3>T</h3><code>c</code>", Theme(accent="#123456", code_background="#abcdef")
    )
    assert '<h3 style="color: #123456' in html
    assert '<code style="color: #123456; background-color: #abcdef;' in html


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


def test_personality_catalogue_gives_labels_in_the_interface_language() -> None:
    catalogue = personality_catalogue()
    assert "formality (Formalité): familiar = « familier »" in catalogue
    assert "humour (Humour): de 0 (aucun) à 5 (très marqué)" in catalogue
    assert "always use the labels" in catalogue


def test_message_time_today_and_older() -> None:
    now = datetime(2026, 12, 9, 18, 0)
    assert message_time(datetime(2026, 12, 9, 14, 32), now) == "14:32"
    assert message_time(datetime(2026, 12, 7, 9, 5), now) == "07/12/2026 09:05"


def test_short_ids_are_never_shown_to_the_person() -> None:
    # Bug: replies showed "(#9c168411)" after an email, an id meant for the tools only.
    html = model_text_html(
        "**2027-03-08** : Alex Martin — Revue Orion (#9c1684aa)\n- Agenda #ab12cd34, lu"
    )
    assert "#" not in html
    assert "Revue Orion</p>" in html or "Revue Orion<" in html
    assert "Agenda, lu" in html
    assert "#1 de la liste" in model_text_html("Le #1 de la liste")  # not an id
    card = outlook_action_text(
        ActionKind.MAIL_READ,
        {"read": True, "mail": "outlook: 2027-03-08 Alex Martin — Revue Orion #9c1684aa"},
    )
    assert "#9c1684aa" not in card and "Revue Orion" in card
