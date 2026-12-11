"""Sources under an answer: files show their excerpt, emails their subject only."""

from __future__ import annotations

from tancrede.domain.evidence import Evidence
from tancrede.ui.presenters import sources_html

EMAIL = "outlook: 2027-03-09 09:30 Alex Martin — Orion bench booking #eb66c623"
BODY = "Subject: Orion bench booking From: Alex Martin Hello Sam, the bench is booked."


def test_email_source_shows_its_subject_not_its_body() -> None:
    # Bug: the whole email was printed again under the answer.
    html = sources_html((Evidence("E1", 7, 1, "para:1-2", EMAIL, BODY),))
    assert "Orion bench booking" in html and "Alex Martin" in html and "2027-03-09" in html
    assert "the bench is booked" not in html
    assert "#eb66c623" not in html and "para:1-2" not in html


def test_file_source_keeps_its_excerpt() -> None:
    html = sources_html((Evidence("E1", 3, 2, "para:1-3", "/notes/orion.md", "Bench booked."),))
    assert "Bench booked." in html and "para:1-3" in html
