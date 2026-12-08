"""T-CONFL-01 core rules (R5): contradictions are found, shown, never resolved."""

from __future__ import annotations

from datetime import date

from tancrede.domain.evidence import Evidence
from tancrede.services.conflict_detector import detect_contradictions, find_dates

QUESTION = "When is the Orion prototype review?"


def _evidence(number: int, source_id: int, excerpt: str) -> Evidence:
    return Evidence(f"E{number}", source_id, 1, "para:1-1", f"/fictitious/{source_id}.md", excerpt)


KICKOFF = _evidence(
    1,
    10,
    "Author: Alice Martin (fictitious). Date: 2026-09-02.\n\n"
    "The Orion prototype review is scheduled for **2027-03-15**.",
)
STATUS = _evidence(
    2,
    20,
    "Author: Ben Okafor (fictitious). Date: 2026-11-04.\n\n"
    "Bench delivery slipped; the Orion prototype review is now planned for **2027-04-01**.",
)


def test_find_dates_in_supported_formats() -> None:
    assert find_dates("due 2027-03-15") == [date(2027, 3, 15)]
    assert find_dates("prévue le 15/03/2027") == [date(2027, 3, 15)]
    assert find_dates("revue le 1er avril 2027") == [date(2027, 4, 1)]
    assert find_dates("review on 15 March 2027 or March 16, 2027") == [
        date(2027, 3, 15),
        date(2027, 3, 16),
    ]
    assert find_dates("version 2027-13-45, 31/02/2027") == []


def test_t_confl_01_two_deadlines_are_both_reported() -> None:
    [found] = detect_contradictions(QUESTION, [KICKOFF, STATUS])
    assert found.subject == ("orion", "prototype", "review")
    assert [(c.value, c.evidence_id) for c in found.claims] == [
        (date(2027, 3, 15), "E1"),
        (date(2027, 4, 1), "E2"),
    ]


def test_document_dates_unrelated_to_the_question_are_ignored() -> None:
    assert detect_contradictions("Who wrote the memo?", [KICKOFF, STATUS]) == []


def test_agreeing_sources_are_not_a_contradiction() -> None:
    same = _evidence(2, 20, "The Orion prototype review is confirmed for 2027-03-15.")
    assert detect_contradictions(QUESTION, [KICKOFF, same]) == []


def test_dates_within_one_source_are_not_a_contradiction() -> None:
    both = _evidence(
        1,
        10,
        "The Orion prototype review was planned for 2027-03-15. "
        "The Orion prototype review moved to 2027-04-01.",
    )
    assert detect_contradictions(QUESTION, [both]) == []
