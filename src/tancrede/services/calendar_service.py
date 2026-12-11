"""Calendar events for the brief and the agent, filtered by classification (SPEC §5, §17)."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from tancrede.adapters.extraction import ExtractedDocument
from tancrede.domain.calendar import CalendarEvent, day_bounds
from tancrede.policy.classification import ClassificationFilter

CACHE_SECONDS = 60.0  # the agent asks at every turn; Outlook is slow to query


class CalendarSource(Protocol):
    def events(self, start: datetime, end: datetime) -> list[CalendarEvent]: ...


class CalendarService:
    """Read only. Events carrying an excluded label are dropped: nothing about them is shown."""

    def __init__(
        self,
        source: CalendarSource,
        classifier: ClassificationFilter,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._classifier = classifier
        self._monotonic = monotonic
        self._cache: dict[tuple[datetime, datetime], tuple[float, list[CalendarEvent]]] = {}

    def between(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        """Raises `SourceUnavailable` when the calendar cannot be read."""
        return [e for e in self._read(start, end) if self._allowed(e)]

    def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        """Times of the events that take time (not all-day ones), labelled ones included:
        their time counts, nothing else about them is kept."""
        return [(e.start, e.end) for e in self._read(start, end) if not e.all_day]

    def _read(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        key = (start, end)
        cached = self._cache.get(key)
        if cached is not None and self._monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        events = sorted(self._source.events(start, end), key=lambda e: (e.start, e.end))
        now = self._monotonic()
        self._cache = {k: v for k, v in self._cache.items() if now - v[0] < CACHE_SECONDS}
        self._cache[key] = (now, events)
        return events

    def day(self, day: date) -> list[CalendarEvent]:
        return self.between(*day_bounds(day))

    def coming(self, today: date, days: int) -> list[CalendarEvent]:
        start, _ = day_bounds(today)
        return self.between(start, start + timedelta(days=days))

    def _allowed(self, event: CalendarEvent) -> bool:
        if event.private:
            return True  # times only, nothing else is kept
        document = ExtractedDocument(path=Path("event"), kind="event", text=event.text() or "-")
        return self._classifier.classify(document).allowed
