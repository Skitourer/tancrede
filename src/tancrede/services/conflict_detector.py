"""Contradiction detection on dates (R5, T-CONFL-01). Pure and deterministic.

A date claim is a sentence of an excerpt carrying a date. Two claims contradict
each other when they come from different sources, give different dates and talk
about the same subject: they share at least `min(2, n)` of the `n` question
keywords. Anchoring on the question avoids flagging unrelated dates (document
dates, other milestones). Contradictions are reported, never resolved: "most
recent wins" is not a rule (R5).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from datetime import date

from tancrede.domain.evidence import Contradiction, DateClaim, Evidence
from tancrede.domain.text import keywords, normalize

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}  # fmt: skip
_MONTH = "|".join(MONTHS)
ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DMY_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")  # French order: day/month/year
DAY_MONTH_RE = re.compile(rf"\b(\d{{1,2}})(?:er)? ({_MONTH}) (\d{{4}})\b")
MONTH_DAY_RE = re.compile(rf"\b({_MONTH}) (\d{{1,2}}), (\d{{4}})\b")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _safe_date(year: str, month: str | int, day: str) -> date | None:
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def find_dates(sentence: str) -> list[date]:
    """Dates written as `2027-03-15`, `15/03/2027`, `15 mars 2027` or `March 15, 2027`."""
    text = normalize(sentence)
    found = [_safe_date(y, m, d) for y, m, d in ISO_RE.findall(text)]
    found += [_safe_date(y, m, d) for d, m, y in DMY_RE.findall(text)]
    found += [_safe_date(y, MONTHS[m], d) for d, m, y in DAY_MONTH_RE.findall(text)]
    found += [_safe_date(y, MONTHS[m], d) for m, d, y in MONTH_DAY_RE.findall(text)]
    return sorted({d for d in found if d is not None})


def _claims(evidence: Sequence[Evidence]) -> Iterator[DateClaim]:
    for item in evidence:
        for sentence in SENTENCE_RE.split(item.excerpt):
            for value in find_dates(sentence):
                yield DateClaim(value, item.id, sentence.strip())


def detect_contradictions(question: str, evidence: Sequence[Evidence]) -> list[Contradiction]:
    terms = set(keywords(question))
    if not terms:
        return []
    needed = min(2, len(terms))
    source_of = {e.id: e.source_id for e in evidence}
    relevant = [
        (claim, frozenset(terms & set(keywords(claim.sentence)))) for claim in _claims(evidence)
    ]
    relevant = [(c, s) for c, s in relevant if len(s) >= needed]

    groups: list[tuple[set[str], list[DateClaim]]] = []
    for claim, subject in relevant:
        for group_subject, group_claims in groups:
            if len(subject & group_subject) >= needed:
                group_subject &= subject
                group_claims.append(claim)
                break
        else:
            groups.append((set(subject), [claim]))

    contradictions: list[Contradiction] = []
    for subject, claims in groups:
        sources = {source_of[c.evidence_id] for c in claims}
        if len(sources) > 1 and len({c.value for c in claims}) > 1:
            ordered = tuple(sorted(claims, key=lambda c: (c.value, c.evidence_id)))
            contradictions.append(Contradiction(tuple(sorted(subject)), ordered))
    return contradictions
