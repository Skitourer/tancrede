"""`tancrede version` and `tancrede credits`: what is installed, who made it, what it uses.

Everything comes from the installed package metadata, so it stays true after an upgrade.
Nothing here prints a path: the output is meant to be pasted into a bug report.
"""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass
from enum import StrEnum
from importlib.metadata import PackageNotFoundError, distribution, version
from pathlib import Path, PureWindowsPath

from tancrede import __version__
from tancrede.i18n import t

PACKAGE = "tancrede"
REPOSITORY = "https://github.com/Skitourer/tancrede"
REQUIREMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Bundled fonts (ui/assets/fonts): name, copyright holder, licence file.
FONTS = (
    ("Atkinson Hyperlegible", "© 2020 Braille Institute of America", "OFL.txt"),
    (
        "Atkinson Hyperlegible Mono",
        "© 2020-2024 The Atkinson Hyperlegible Mono Project Authors",
        "OFL-Mono.txt",
    ),
)


class InstallKind(StrEnum):
    UV_TOOL = "uv_tool"
    PIP = "pip"
    SOURCE = "source"


def install_kind(prefix: str, repo: Path | None) -> InstallKind:
    """How this copy was installed: a source checkout, `uv tool install`, else pip."""
    if repo is not None:
        return InstallKind.SOURCE
    # PureWindowsPath splits on both separators, so one rule reads both platforms.
    parts = [part.lower() for part in PureWindowsPath(prefix).parts]
    if "tools" in parts and "uv" in parts:
        return InstallKind.UV_TOOL
    return InstallKind.PIP


def installed_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "-"


def version_lines(prefix: str, repo: Path | None) -> list[str]:
    """Versions of Tancrède, Python and Qt, the system and the kind of install."""
    system = f"{platform.system()} {platform.release()} ({platform.machine()})"
    return [
        f"Tancrède {__version__}",
        f"Python {platform.python_version()}",
        f"PySide6 {installed_version('pyside6-essentials')}",
        t("about.system", system=system),
        t("about.install", kind=t(f"about.kind.{install_kind(prefix, repo).value}")),
    ]


@dataclass(frozen=True)
class Library:
    name: str
    version: str
    licence: str


def libraries() -> list[Library]:
    """Direct runtime dependencies installed on this computer, with their licence."""
    try:
        requires = distribution(PACKAGE).requires or []
    except PackageNotFoundError:
        return []
    found: dict[str, Library] = {}
    for requirement in requires:
        match = REQUIREMENT_NAME.match(requirement)
        if match is None or "extra ==" in requirement.replace("extra==", "extra =="):
            continue
        try:
            installed = distribution(match.group(0))
        except PackageNotFoundError:  # excluded by a platform marker on this computer
            continue
        metadata = installed.metadata
        licence = metadata.get("License-Expression") or metadata.get("License") or "?"
        name = metadata["Name"]
        found[name.lower()] = Library(name, installed.version, licence.splitlines()[0][:60])
    return [found[key] for key in sorted(found)]


def credits_lines() -> list[str]:
    """Author, licence, AI help, fonts and libraries."""
    lines = [
        f"Tancrède {__version__}",
        t("about.author", author="Skitourer", licence="MIT"),
        REPOSITORY,
        t("about.claude"),
        "",
        t("about.fonts"),
    ]
    lines += [f"  {name}, {holder} — SIL OFL 1.1 ({file})" for name, holder, file in FONTS]
    lines += ["", t("about.libraries")]
    lines += [f"  {lib.name} {lib.version} — {lib.licence}" for lib in libraries()]
    return lines
