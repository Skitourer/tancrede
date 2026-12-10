"""Third-party licence notices shipped with the standalone builds.

A standalone build bundles Python, Qt (through PySide6) and every runtime dependency, so
their licence texts travel with it: each distribution's own licence files, the LGPL-3.0
and GPL-3.0 texts Qt and PySide6 are used under (their wheels only carry the commercial
licence text), and Python's licence.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from importlib.metadata import Distribution, PackageNotFoundError, distribution, distributions
from pathlib import Path

GNU_TEXTS = Path(__file__).resolve().parent / "licenses"
LICENSE_FILE = re.compile(r"(licen[cs]e|copying|notice|authors)", re.IGNORECASE)
REQUIREMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
QT_NOTE = (
    "Qt and PySide6 are used under the GNU LGPL version 3 (licenses/LGPL-3.0.txt, which\n"
    "builds on licenses/GPL-3.0.txt). They are dynamically linked: the Qt and PySide6\n"
    "libraries in this folder can be replaced by compatible builds of your own.\n"
    "Sources: https://code.qt.io and https://download.qt.io/official_releases/QtForPython/\n"
)


def normalize(name: str) -> str:
    """Distribution name in normalized form (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str | None:
    """Name of a `Requires-Dist` entry, or None for an optional extra."""
    if "extra ==" in requirement.replace("extra==", "extra =="):
        return None
    match = REQUIREMENT_NAME.match(requirement.strip())
    return normalize(match.group(0)) if match else None


def runtime_distributions(root: str) -> list[Distribution]:
    """`root` and its installed runtime dependencies, transitively, sorted by name.

    A requirement whose platform marker excludes this machine is not installed, so it is
    skipped: the list matches what the build bundles on this platform."""
    seen: dict[str, Distribution] = {}
    pending = [normalize(root)]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        try:
            found = distribution(name)
        except PackageNotFoundError:
            continue
        seen[name] = found
        for requirement in found.requires or []:
            dependency = requirement_name(requirement)
            if dependency is not None and dependency not in seen:
                pending.append(dependency)
    return [seen[name] for name in sorted(seen)]


def top_level_names(found: Distribution) -> set[str]:
    """Top-level modules and packages a distribution installed (`pkg`, `mod.pyd`…)."""
    names: set[str] = set()
    for packaged in found.files or []:
        first = packaged.parts[0]
        if first.endswith((".dist-info", ".data")) or first in ("..", "__pycache__"):
            continue
        names.add(first.split(".")[0])
    return names


def bundled_distributions(root: str, build: Path) -> list[Distribution]:
    """Runtime dependencies of `root`, plus any installed distribution whose code the
    build folder holds (optional imports Nuitka followed, e.g. `charset_normalizer`)."""
    found = {normalize(d.metadata["Name"]): d for d in runtime_distributions(root)}
    present = {path.name.split(".")[0] for path in build.iterdir()}
    for candidate in distributions():
        name = normalize(candidate.metadata["Name"])
        if name not in found and top_level_names(candidate) & present:
            found[name] = candidate
    return [found[name] for name in sorted(found)]


def license_files(found: Distribution) -> list[Path]:
    """Licence files a distribution installed (in its metadata folder or next to its code)."""
    paths: list[Path] = []
    for packaged in found.files or []:
        if LICENSE_FILE.search(packaged.name) and packaged.suffix.lower() in ("", ".txt", ".md"):
            path = Path(str(packaged.locate()))
            if path.is_file():
                paths.append(path)
    return paths


def notice_line(found: Distribution) -> str:
    metadata = found.metadata
    licence = metadata.get("License-Expression") or metadata.get("License") or "see files"
    licence = licence.splitlines()[0][:80] if licence else "see files"
    return f"{metadata['Name']} {found.version}: {licence}"


def python_license() -> Path:
    """Licence file of the Python that runs the build (and is bundled with it)."""
    base = Path(sys.base_prefix)
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    for candidate in (base / "LICENSE.txt", base / "lib" / version / "LICENSE.txt"):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"no LICENSE.txt for Python under {base}")


def write_notices(target: Path, distributions: Iterable[Distribution]) -> Path:
    """Copy every licence text under `target/licenses/` and write the notices index."""
    folder = target / "licenses"
    folder.mkdir(parents=True, exist_ok=True)
    lines = ["Third-party software bundled with Tancrede", "", QT_NOTE]
    for found in distributions:
        name = normalize(found.metadata["Name"])
        lines.append(notice_line(found))
        for path in license_files(found):
            destination = folder / name / path.name
            if destination.exists():  # same file name in two places: keep both
                destination = folder / name / f"{path.parent.name}-{path.name}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(path.read_bytes())
    for text in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        (folder / text).write_bytes((GNU_TEXTS / text).read_bytes())
    python_folder = folder / "python"
    python_folder.mkdir(exist_ok=True)
    (python_folder / "LICENSE.txt").write_bytes(python_license().read_bytes())
    lines.append(f"Python {sys.version.split()[0]}: PSF-2.0 (licenses/python)")
    notices = target / "THIRD-PARTY-NOTICES.txt"
    notices.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return notices
