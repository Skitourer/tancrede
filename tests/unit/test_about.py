"""`tancrede help`, `version` and `credits`."""

from __future__ import annotations

import platform
from pathlib import Path

import pytest

from tancrede import __version__
from tancrede.app.about import InstallKind, credits_lines, install_kind, libraries, version_lines
from tancrede.app.cli import main
from tancrede.i18n import t


@pytest.mark.parametrize(
    ("prefix", "repo", "kind"),
    [
        ("/home/someone/.local/share/uv/tools/tancrede", None, InstallKind.UV_TOOL),
        (r"C:\Users\someone\AppData\Roaming\uv\tools\tancrede", None, InstallKind.UV_TOOL),
        ("/home/someone/venv", None, InstallKind.PIP),
        ("/anything", Path("/src/tancrede"), InstallKind.SOURCE),
    ],
)
def test_install_kind(prefix: str, repo: Path | None, kind: InstallKind) -> None:
    assert install_kind(prefix, repo) == kind


def test_version_lines_name_versions_without_paths() -> None:
    lines = version_lines("/home/someone/venv", None)
    assert lines[0] == f"Tancrède {__version__}"
    assert f"Python {platform.python_version()}" in lines
    assert any(line.startswith("PySide6 6.") for line in lines)
    assert t("about.install", kind=t("about.kind.pip")) in lines
    assert not any("someone" in line for line in lines)


def test_credits_name_author_claude_fonts_and_libraries() -> None:
    text = "\n".join(credits_lines())
    assert "Skitourer" in text and "MIT" in text and t("about.claude") in text
    assert "Atkinson Hyperlegible Mono" in text and "SIL OFL 1.1" in text
    names = {lib.name.lower() for lib in libraries()}
    assert {"httpx", "pydantic", "pyside6_essentials"} <= names
    assert "pytest" not in names  # development tools are not credited as used


def test_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert f"Tancrède {__version__}" in capsys.readouterr().out
    assert main(["credits"]) == 0
    assert t("about.libraries") in capsys.readouterr().out


@pytest.mark.parametrize(("topic", "expected"), [([], "uninstall"), (["config"], "connectors")])
def test_help_prints_the_help_of_a_topic(
    topic: list[str], expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["help", *topic])
    assert stop.value.code == 0
    assert expected in capsys.readouterr().out


def test_help_of_an_unknown_command_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["help", "fly"])
    assert stop.value.code == 2
