"""Sources are named to a model without the folders of their path."""

from __future__ import annotations

import pytest

from tancrede.domain.evidence import model_source_name


@pytest.mark.parametrize(
    ("path_ref", "expected"),
    [
        (r"C:\Users\someone\Documents\Orion\plan.md", "plan.md"),
        (r"\\server\share\Orion\plan.md", "plan.md"),
        ("/home/someone/Documents/plan.md", "plan.md"),
        ("note:12", "note:12"),
        ("outlook:Inbox#a1b2", "outlook:Inbox#a1b2"),
        ("relative/plan.md", "relative/plan.md"),
    ],
)
def test_model_source_name(path_ref: str, expected: str) -> None:
    assert model_source_name(path_ref) == expected
