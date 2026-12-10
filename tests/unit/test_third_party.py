"""Third-party licence notices of the standalone builds (`tools/third_party.py`)."""

from __future__ import annotations

from importlib.metadata import distribution
from pathlib import Path

import pytest
import third_party


@pytest.mark.parametrize(
    ("requirement", "expected"),
    [
        ("pydantic>=2.9", "pydantic"),
        ("PySide6_Essentials>=6.12,<6.13", "pyside6-essentials"),
        ("pywin32>=311 ; sys_platform == 'win32'", "pywin32"),
        ('email-validator>=2 ; extra == "email"', None),
        ("rich; extra=='cli'", None),
    ],
)
def test_requirement_name(requirement: str, expected: str | None) -> None:
    assert third_party.requirement_name(requirement) == expected


def test_runtime_distributions_follow_dependencies() -> None:
    names = {
        third_party.normalize(d.metadata["Name"])
        for d in third_party.runtime_distributions("tancrede")
    }
    assert {"tancrede", "pydantic", "pydantic-core", "pyside6-essentials", "shiboken6"} <= names
    assert "pytest" not in names  # development tools are not bundled


def test_bundled_distributions_add_code_found_in_the_build(tmp_path: Path) -> None:
    (tmp_path / "charset_normalizer").mkdir()
    names = {
        third_party.normalize(d.metadata["Name"])
        for d in third_party.bundled_distributions("tancrede", tmp_path)
    }
    assert "charset-normalizer" in names
    assert "pytest" not in names


def test_write_notices_copies_texts_and_lists_versions(tmp_path: Path) -> None:
    pydantic = distribution("pydantic")
    notices = third_party.write_notices(tmp_path, [pydantic])
    text = notices.read_text(encoding="utf-8")
    assert f"pydantic {pydantic.version}: MIT" in text
    assert "GNU LGPL version 3" in text and "Python 3." in text
    licenses = tmp_path / "licenses"
    assert (licenses / "pydantic" / "LICENSE").is_file()
    assert "LESSER GENERAL PUBLIC LICENSE" in (licenses / "LGPL-3.0.txt").read_text("utf-8")
    assert "GENERAL PUBLIC LICENSE" in (licenses / "GPL-3.0.txt").read_text("utf-8")
    assert (licenses / "python" / "LICENSE.txt").is_file()


def test_python_license_is_found() -> None:
    assert third_party.python_license().is_file()
