"""`dev` / `real` profiles: the development safeguard (SPEC §11).

`dev` works only on the synthetic corpus inside the repository, with mock
gateways. `real` works on the user's data, outside any coding-assistant
terminal, with its data in the user data directory (see `real_root`).
"""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from platformdirs import user_data_dir

from tancrede.config.settings import ClassificationConfig, GatewayConfig, LabelRule, Settings
from tancrede.domain.errors import ProfileViolation

APP_DIR_NAME = "Tancrede"
HOME_ENV = "TANCREDE_HOME"
PROFILE_ENV = "TANCREDE_PROFILE"
DEV_DATA_DIR = ".dev-data"
DEV_CONFIG_FILE = "dev.toml"

# Environment variables revealing a VS Code or Claude Code terminal (open point DEV-O-06).
# (name, expected value) — `None` means "present with any value".
CODING_ASSISTANT_MARKERS: tuple[tuple[str, str | None], ...] = (
    ("TERM_PROGRAM", "vscode"),
    ("VSCODE_PID", None),
    ("VSCODE_IPC_HOOK_CLI", None),
    ("VSCODE_GIT_IPC_HANDLE", None),
    ("VSCODE_INJECTION", None),
    ("CLAUDECODE", None),
    ("CLAUDE_CODE_ENTRYPOINT", None),
)


class Profile(StrEnum):
    DEV = "dev"
    REAL = "real"


@dataclass(frozen=True)
class ProfilePaths:
    root: Path
    config_file: Path
    database: Path
    logs_dir: Path


def repo_root() -> Path | None:
    """The source checkout this package runs from, if any."""
    candidate = Path(__file__).resolve().parents[3]
    pyproject = candidate / "pyproject.toml"
    if pyproject.is_file() and 'name = "tancrede"' in pyproject.read_text(encoding="utf-8"):
        return candidate
    return None


def real_root(environ: Mapping[str, str]) -> Path:
    """User data directory: `%LOCALAPPDATA%\\Tancrede` on Windows,
    `$XDG_DATA_HOME/Tancrede` (default `~/.local/share/Tancrede`) on Linux.
    `TANCREDE_HOME` overrides it (portable installs, tests)."""
    override = environ.get(HOME_ENV)
    if override:
        return Path(override)
    return Path(user_data_dir(APP_DIR_NAME, appauthor=False, roaming=False))


def resolve_paths(profile: Profile, environ: Mapping[str, str], repo: Path | None) -> ProfilePaths:
    if profile is Profile.DEV:
        if repo is None:
            raise ProfileViolation("dev_needs_checkout")
        root = repo / DEV_DATA_DIR
        config_file = repo / DEV_CONFIG_FILE
    else:
        root = real_root(environ)
        config_file = root / "config.toml"
    return ProfilePaths(
        root=root,
        config_file=config_file,
        database=root / "tancrede.db",
        logs_dir=root / "logs",
    )


def coding_assistant_markers(environ: Mapping[str, str]) -> list[str]:
    found: list[str] = []
    for name, expected in CODING_ASSISTANT_MARKERS:
        value = environ.get(name)
        if value is None:
            continue
        if expected is None or value.lower() == expected:
            found.append(name)
    return found


def ensure_real_allowed_here(environ: Mapping[str, str]) -> None:
    """T-DEV-02: `real` never starts from a VS Code or Claude Code terminal."""
    markers = coding_assistant_markers(environ)
    if markers:
        raise ProfileViolation("real_in_coding_terminal", markers=", ".join(markers))


def _is_within(path: Path, parent: Path) -> bool:
    return path.resolve().is_relative_to(parent.resolve())


def _check_dev_tame(settings: Settings, repo: Path) -> None:
    """`dev` never touches the real TAME list: its home must be in the repo or a temporary
    directory (SPEC §11 rule 7, T-TAME-04)."""
    if settings.tasks.store != "tame":
        return
    home = settings.tasks.tame_home
    if home is None or not (
        _is_within(home, repo) or _is_within(home, Path(tempfile.gettempdir()))
    ):
        raise ProfileViolation("dev_tame_home")


def check_profile(
    profile: Profile, settings: Settings, paths: ProfilePaths, repo: Path | None
) -> None:
    """Startup checks for the selected profile (T-DEV-01)."""
    if profile is Profile.DEV:
        assert repo is not None  # guaranteed by resolve_paths
        outside = [p for p in settings.allowed_folders if not _is_within(p, repo)]
        if outside:
            raise ProfileViolation("dev_folders_outside", count=len(outside))
        not_mock = sorted(n for n, g in settings.gateways.items() if g.type != "mock")
        if not_mock:
            raise ProfileViolation("dev_mock_only", names=", ".join(not_mock))
        _check_dev_tame(settings, repo)
        if settings.outlook.enabled:  # it would read the real mailbox (T-OUTLOOK-04)
            raise ProfileViolation("dev_outlook")
    else:
        if repo is not None and _is_within(paths.root, repo):
            raise ProfileViolation("real_data_in_repo")


def default_dev_settings(repo: Path) -> Settings:
    """Settings used by `dev` when no `dev.toml` exists."""
    return Settings(
        mode="enclave",
        allowed_folders=[repo / "fixtures" / "synthetic"],
        default_gateway="mock",
        gateways={"mock": GatewayConfig(type="mock")},
        classification=ClassificationConfig(
            excluded_labels=[LabelRule(name="FICTIVE-SECRET", patterns=["FICTIVE-SECRET"])],
            included_labels=[LabelRule(name="FICTIVE-INTERNAL", patterns=["FICTIVE-INTERNAL"])],
        ),
    )


def default_profile(environ: Mapping[str, str], repo: Path | None) -> str:
    """Profile used without `--profile`: `TANCREDE_PROFILE`, else `dev` in a source
    checkout and `real` in an installed package, where `dev` can never start."""
    fallback = Profile.DEV if repo is not None else Profile.REAL
    return environ.get(PROFILE_ENV, fallback.value)
