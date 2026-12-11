"""Calendar events read from a local calendar (SPEC §17), and what their time is for (§14)."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum


class ShowAs(StrEnum):
    """How the calendar shows the time to others (Outlook "Show as")."""

    FREE = "free"
    TENTATIVE = "tentative"
    BUSY = "busy"
    OUT_OF_OFFICE = "out_of_office"
    ELSEWHERE = "elsewhere"


class TimeKind(StrEnum):
    """What an event's time is for, in the cognitive load (SPEC §14)."""

    MEETING = "meeting"
    FOCUS = "focus"  # time the person blocks to work undisturbed: free time, not a meeting
    AWAY = "away"  # leave or travel: not part of the working day
    PERSONAL = "personal"  # personal appointment, sport…: not part of the working day
    FREE = "free"  # shown as free: takes no time


@dataclass(frozen=True)
class CalendarEvent:
    """One occurrence; `private` events keep only their times and categories."""

    subject: str
    start: datetime
    end: datetime
    location: str = ""
    all_day: bool = False
    private: bool = False
    detail: str = ""  # body excerpt, only for the classification filter
    ref: str = ""  # short id of this occurrence, to answer an invitation (#38)
    invitation: bool = False  # a meeting received from someone else
    organizer: str = ""  # who sent the invitation (display name), for invitations only
    categories: tuple[str, ...] = ()
    show_as: ShowAs = ShowAs.BUSY
    kind: TimeKind = TimeKind.MEETING  # set by `CalendarService` from `TimeRules`

    def text(self) -> str:
        """Everything the classification filter must see (SPEC §5)."""
        return "\n".join(part for part in (self.subject, self.location, self.detail) if part)


@dataclass(frozen=True)
class TimeRules:
    """Names that mark an event's kind, as an Outlook category or at the start of its
    subject; case and accents ignored (maintainer's choice of default names)."""

    focus: tuple[str, ...] = ("concentration", "focus", "travail")
    away: tuple[str, ...] = ("congés", "déplacement")
    personal: tuple[str, ...] = ("perso",)


def time_kind(event: CalendarEvent, rules: TimeRules) -> TimeKind:
    """Names win over "Show as": a focus block shown as busy to others is still focus."""
    for kind, names in (
        (TimeKind.AWAY, rules.away),
        (TimeKind.PERSONAL, rules.personal),
        (TimeKind.FOCUS, rules.focus),
    ):
        if _named(event, names):
            return kind
    if event.show_as is ShowAs.FREE:
        return TimeKind.FREE
    if event.show_as is ShowAs.OUT_OF_OFFICE:
        return TimeKind.AWAY
    return TimeKind.MEETING


def _named(event: CalendarEvent, names: tuple[str, ...]) -> bool:
    wanted = {_plain(name) for name in names if name.strip()}
    if any(_plain(category) in wanted for category in event.categories):
        return True
    subject = _plain(event.subject).lstrip("[](){}-–—:#*•· ")
    return any(
        subject.startswith(name) and not subject[len(name) : len(name) + 1].isalnum()
        for name in wanted
    )


def _plain(text: str) -> str:
    """Lower case without accents, so "Congés" matches "conges"."""
    decomposed = unicodedata.normalize("NFKD", text.strip().casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


@dataclass(frozen=True)
class TimeBlock:
    """An event's time and kind, nothing else (labelled and private events included)."""

    start: datetime
    end: datetime
    kind: TimeKind


def day_bounds(day: date) -> tuple[datetime, datetime]:
    """Local midnight to the next midnight."""
    start = datetime.combine(day, time())
    return start, start + timedelta(days=1)
