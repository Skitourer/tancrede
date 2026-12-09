"""Intent rules and due dates in words (SPEC §14), pure."""

from __future__ import annotations

from datetime import date

import pytest

from tancrede.domain.dates import parse_due
from tancrede.domain.intents import IntentKind, detect_intent

TODAY = date(2027, 3, 10)  # a Wednesday


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("demain", date(2027, 3, 11)),
        ("après-demain", date(2027, 3, 12)),
        ("aujourd’hui", TODAY),
        ("vendredi", date(2027, 3, 12)),
        ("mercredi", date(2027, 3, 17)),  # same weekday: next week
        ("lundi prochain", date(2027, 3, 15)),
        ("dans 3 jours", date(2027, 3, 13)),
        ("la semaine prochaine", date(2027, 3, 17)),
        ("le 12 mars", date(2027, 3, 12)),
        ("1er février", date(2028, 2, 1)),  # already past this year
        ("12/03", date(2027, 3, 12)),
        ("05/04/28", date(2028, 4, 5)),
        ("2027-04-01", date(2027, 4, 1)),
        ("avant le 5 avril 2028", date(2028, 4, 5)),
        ("30 février", None),
        ("quand tu peux", None),
    ],
)
def test_parse_due(text: str, expected: date | None) -> None:
    assert parse_due(text, TODAY) == expected


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        ("bonjour", IntentKind.GREETING),
        ("Bonjour Tancrède !", IntentKind.GREETING),
        ("Salut, ça va ?", IntentKind.GREETING),
        ("hello", IntentKind.GREETING),
        ("salut, quand est la revue Orion ?", IntentKind.QUESTION),
        ("merci beaucoup !", IntentKind.THANKS),
        ("super", IntentKind.THANKS),
        ("aide", IntentKind.HELP),
        ("Que peux-tu faire ?", IntentKind.HELP),
        ("Qu'est-ce que je dois faire aujourd'hui ?", IntentKind.BRIEF),
        ("Par quoi commencer ?", IntentKind.BRIEF),
        ("top 5 de mes priorités", IntentKind.BRIEF),
        ("Je me sens débordé", IntentKind.BRIEF),
        ("When is the Orion prototype review?", IntentKind.QUESTION),
        ("en vrac : appeler le labo, relire le rapport", IntentKind.BRAIN_DUMP),
        ("Vide-tête", IntentKind.BRAIN_DUMP),
        ("- relire le rapport\n- appeler le labo", IntentKind.BRAIN_DUMP),
        ("- quel jour ?\n- et où ?", IntentKind.QUESTION),
    ],
)
def test_detect_kind(message: str, kind: IntentKind) -> None:
    assert detect_intent(message, TODAY).kind is kind


@pytest.mark.parametrize(
    ("message", "text"),
    [
        ("Note : appeler Marc pour le banc", "appeler Marc pour le banc"),
        ("note que la revue est décalée", "la revue est décalée"),
        ("Retiens que le labo ferme lundi", "le labo ferme lundi"),
        ("À retenir : badge à renouveler", "badge à renouveler"),
    ],
)
def test_note_capture(message: str, text: str) -> None:
    intent = detect_intent(message, TODAY)
    assert intent.kind is IntentKind.NOTE and intent.text == text


@pytest.mark.parametrize(
    ("message", "title", "project", "due"),
    [
        (
            "Ajoute une tâche réserver le banc au projet Orion pour vendredi",
            "réserver le banc",
            "Orion",
            date(2027, 3, 12),
        ),
        (
            "ajoute la tâche « Relire le rapport » pour le 12/04 au projet Helios",
            "Relire le rapport",
            "Helios",
            date(2027, 4, 12),
        ),
        ("Ajoute une tâche acheter du café", "acheter du café", None, None),
        (
            "nouvelle tâche : préparer la démo pour demain",
            "préparer la démo",
            None,
            date(2027, 3, 11),
        ),
        ("ajoute une tâche réviser pour un examen", "réviser pour un examen", None, None),
    ],
)
def test_task_command(message: str, title: str, project: str | None, due: date | None) -> None:
    intent = detect_intent(message, TODAY)
    assert (intent.kind, intent.text, intent.project, intent.due) == (
        IntentKind.TASK,
        title,
        project,
        due,
    )


def test_project_command() -> None:
    intent = detect_intent("Crée un projet « Helios »", TODAY)
    assert (intent.kind, intent.text) == (IntentKind.PROJECT, "Helios")


def test_english_task_with_project_and_for_date() -> None:
    intent = detect_intent("Add a task proofread the minutes to project Orion for Friday", TODAY)
    assert (intent.text, intent.project, intent.due) == (
        "proofread the minutes",
        "Orion",
        date(2027, 3, 12),
    )
    flowers = detect_intent("Add a task buy flowers for mum", TODAY)
    assert (flowers.text, flowers.due) == ("buy flowers for mum", None)  # not a date: kept


@pytest.mark.parametrize(
    ("message", "text"),
    [
        ("Découpe la tâche revue prototype", "revue prototype"),
        ("décompose « Préparer le budget »", "Préparer le budget"),
        ("Break down the task write the report.", "write the report"),
    ],
)
def test_breakdown_requests(message: str, text: str) -> None:
    intent = detect_intent(message, TODAY)
    assert (intent.kind, intent.text) == (IntentKind.BREAKDOWN, text)
