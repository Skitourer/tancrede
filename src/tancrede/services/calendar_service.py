"""Calendar events for the brief and the agent, filtered by classification (SPEC §5, §17)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from tancrede.adapters.extraction import ExtractedDocument
from tancrede.domain.calendar import (
    CalendarEvent,
    TimeBlock,
    TimeKind,
    TimeRules,
    day_bounds,
    time_kind,
)
from tancrede.policy.classification import ClassificationFilter

CACHE_SECONDS = 60.0  # the agent asks at every turn; Outlook is slow to query
FIND_DAYS = 61  # yesterday + EVENT_DAYS_AHEAD of the strong writer (outlook_strong.py)


class CalendarSource(Protocol):
    def events(self, start: datetime, end: datetime) -> list[CalendarEvent]: ...


class CalendarService:
    """Read only. Events carrying an excluded label are dropped: nothing about them is shown."""

    def __init__(
        self,
        source: CalendarSource,
        classifier: ClassificationFilter,
        monotonic: Callable[[], float] = time.monotonic,
        rules: TimeRules | None = None,
        people: Callable[[Iterable[str]], None] | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._today = today
        self._source = source
        self._classifier = classifier
        self._rules = rules or TimeRules()
        self._people = people  # organisers to pseudonymise before any model call
        self._monotonic = monotonic
        self._cache: dict[tuple[datetime, datetime], tuple[float, list[CalendarEvent]]] = {}

    def between(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        """Raises `SourceUnavailable` when the calendar cannot be read."""
        return [e for e in self._read(start, end) if self._allowed(e)]

    def blocks(self, start: datetime, end: datetime) -> list[TimeBlock]:
        """Time and kind of every event, labelled ones included: their time counts, nothing
        else about them is kept. All-day events count only as leave, travel or personal
        time (a day off); "free" events take no time."""
        return [
            TimeBlock(e.start, e.end, e.kind)
            for e in self._read(start, end)
            if e.kind is not TimeKind.FREE
            and (not e.all_day or e.kind in (TimeKind.AWAY, TimeKind.PERSONAL))
        ]

    def _read(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        key = (start, end)
        cached = self._cache.get(key)
        if cached is not None and self._monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        events = sorted(
            (replace(e, kind=time_kind(e, self._rules)) for e in self._source.events(start, end)),
            key=lambda e: (e.start, e.end),
        )
        if self._people is not None:
            self._people([e.organizer for e in events if e.organizer])
        now = self._monotonic()
        self._cache = {k: v for k, v in self._cache.items() if now - v[0] < CACHE_SECONDS}
        self._cache[key] = (now, events)
        return events

    def day(self, day: date) -> list[CalendarEvent]:
        return self.between(*day_bounds(day))

    def coming(self, today: date, days: int) -> list[CalendarEvent]:
        start, _ = day_bounds(today)
        return self.between(start, start + timedelta(days=days))

    def find(self, ref: str) -> CalendarEvent | None:
        """The listed event with this short id, from yesterday to two months ahead (the
        span the strong actions search); labelled and private events have none."""
        start, _ = day_bounds(self._today() - timedelta(days=1))
        found = self.between(start, start + timedelta(days=FIND_DAYS))
        return next((e for e in found if e.ref and e.ref == ref), None)

    def _allowed(self, event: CalendarEvent) -> bool:
        if event.private:
            return True  # times only, nothing else is kept
        document = ExtractedDocument(path=Path("event"), kind="event", text=event.text() or "-")
        return self._classifier.classify(document).allowed
