"""T-LOAD-08/09: what an event's time is for, from Outlook categories, subject or "Show as"."""

from __future__ import annotations

from datetime import datetime

import pytest
from pydantic import ValidationError

from tancrede.config.settings import WorkloadConfig
from tancrede.domain.calendar import CalendarEvent, ShowAs, TimeKind, TimeRules, time_kind

START = datetime(2027, 3, 9, 14)
END = datetime(2027, 3, 9, 16)
RULES = TimeRules()


def event(
    subject: str = "Point Orion", categories: tuple[str, ...] = (), show_as: ShowAs = ShowAs.BUSY
) -> CalendarEvent:
    return CalendarEvent(subject, START, END, categories=categories, show_as=show_as)


@pytest.mark.parametrize(
    ("subject", "categories", "kind"),
    [
        ("Point Orion", (), TimeKind.MEETING),
        ("Bloc perso", ("Concentration",), TimeKind.FOCUS),  # the category wins
        ("Focus time", (), TimeKind.FOCUS),
        ("TRAVAIL : rapport Helios", (), TimeKind.FOCUS),
        ("Point travail équipe", (), TimeKind.MEETING),  # only at the start
        ("Travailleurs sociaux", (), TimeKind.MEETING),  # a whole word
        ("Conges", (), TimeKind.AWAY),  # accents ignored
        ("[Déplacement] Lyon", (), TimeKind.AWAY),
        ("Dentiste", ("Rouge", "perso"), TimeKind.PERSONAL),
        ("Perso - sport", (), TimeKind.PERSONAL),
    ],
)
def test_names_in_categories_or_at_the_start_of_the_subject(
    subject: str, categories: tuple[str, ...], kind: TimeKind
) -> None:
    assert time_kind(event(subject, categories), RULES) is kind


def test_show_as_free_or_out_of_office_without_a_name() -> None:
    assert time_kind(event(show_as=ShowAs.FREE), RULES) is TimeKind.FREE
    assert time_kind(event(show_as=ShowAs.OUT_OF_OFFICE), RULES) is TimeKind.AWAY
    assert time_kind(event("Focus", show_as=ShowAs.FREE), RULES) is TimeKind.FOCUS


def test_private_events_are_recognised_by_their_category_only() -> None:
    private = CalendarEvent("", START, END, private=True, categories=("Perso",))
    assert time_kind(private, RULES) is TimeKind.PERSONAL


def test_names_come_from_the_configuration() -> None:
    rules = TimeRules(focus=("Deep work",), away=(), personal=())
    assert time_kind(event("Deep work"), rules) is TimeKind.FOCUS
    assert time_kind(event("Congés"), rules) is TimeKind.MEETING


def test_configuration_refuses_empty_names() -> None:
    assert WorkloadConfig().rules == RULES
    with pytest.raises(ValidationError, match="workload.focus"):
        WorkloadConfig(focus=["concentration", " "])
