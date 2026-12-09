"""Due dates written in words ("demain", "vendredi", "12/03") → calendar dates (pure)."""

from __future__ import annotations

import re
from datetime import date, timedelta

from tancrede.domain.text import normalize

WEEKDAYS = {
    "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6,
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5,
    "sunday": 6,
}  # fmt: skip
MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}  # fmt: skip
RELATIVE = {
    "aujourd'hui": 0, "aujourd hui": 0, "ce soir": 0, "today": 0, "tonight": 0,
    "demain": 1, "tomorrow": 1, "apres-demain": 2, "apres demain": 2,
    "la semaine prochaine": 7, "semaine prochaine": 7, "next week": 7,
}  # fmt: skip
LEADING_WORDS = re.compile(r"^(?:pour|avant|d'ici|au plus tard|by|before|for|on|le|la|ce|this)\s+")
ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
NUMERIC_RE = re.compile(r"^(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2}|\d{4}))?$")
DAY_MONTH_RE = re.compile(r"^(\d{1,2})(?:er)?\s+([a-z]+)(?:\s+(\d{4}))?$")
IN_DAYS_RE = re.compile(r"^(?:dans|in)\s+(\d{1,3})\s+(?:jours?|days?)$")
WEEKDAY_RE = re.compile(r"^([a-z]+)(?:\s+(?:prochain|next))?$")


def _clean(text: str) -> str:
    cleaned = normalize(text.replace("’", "'")).strip(" .,;:!?")
    while (shorter := LEADING_WORDS.sub("", cleaned)) != cleaned:
        cleaned = shorter
    return cleaned


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_yearly(today: date, month: int, day: int, year: int | None) -> date | None:
    if year is not None:
        return _safe_date(year, month, day)
    found = _safe_date(today.year, month, day)
    if found is not None and found < today:
        found = _safe_date(today.year + 1, month, day)
    return found


def parse_due(text: str, today: date) -> date | None:
    """Date meant by `text`, never in the past for relative forms; None if not a date."""
    value = _clean(text)
    if value in RELATIVE:
        return today + timedelta(days=RELATIVE[value])
    if match := IN_DAYS_RE.match(value):
        return today + timedelta(days=int(match.group(1)))
    if match := ISO_RE.match(value):
        return _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if match := NUMERIC_RE.match(value):
        year = match.group(3)
        full_year = None if year is None else int(year) + (2000 if len(year) == 2 else 0)
        return _next_yearly(today, int(match.group(2)), int(match.group(1)), full_year)
    if (match := DAY_MONTH_RE.match(value)) and match.group(2) in MONTHS:
        year = int(match.group(3)) if match.group(3) else None
        return _next_yearly(today, MONTHS[match.group(2)], int(match.group(1)), year)
    if (match := WEEKDAY_RE.match(value)) and match.group(1) in WEEKDAYS:
        ahead = (WEEKDAYS[match.group(1)] - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    return None
