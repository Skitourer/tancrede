"""Calendar events read from a local calendar (SPEC §17)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


@dataclass(frozen=True)
class CalendarEvent:
    """One occurrence; `private` events keep only their times (no subject or place)."""

    subject: str
    start: datetime
    end: datetime
    location: str = ""
    all_day: bool = False
    private: bool = False
    detail: str = ""  # body excerpt, only for the classification filter
    ref: str = ""  # short id of this occurrence, to answer an invitation (#38)
    invitation: bool = False  # a meeting received from someone else

    def text(self) -> str:
        """Everything the classification filter must see (SPEC §5)."""
        return "\n".join(part for part in (self.subject, self.location, self.detail) if part)


def day_bounds(day: date) -> tuple[datetime, datetime]:
    """Local midnight to the next midnight."""
    start = datetime.combine(day, time())
    return start, start + timedelta(days=1)
