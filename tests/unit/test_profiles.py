"""T-DEV-01, T-DEV-02 and related profile rules (SPEC §11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tancrede.config.profiles import (
    Profile,
    check_profile,
    coding_assistant_markers,
    default_dev_settings,
    default_profile,
    ensure_real_allowed_here,
    repo_root,
    resolve_paths,
)
from tancrede.config.settings import GatewayConfig, Settings, TasksConfig
from tancrede.domain.errors import ProfileViolation


def test_repo_root_is_detected(repo: Path) -> None:
    assert repo_root() == repo


def test_default_dev_settings_pass(repo: Path, clean_env: dict[str, str]) -> None:
    paths = resolve_paths(Profile.DEV, clean_env, repo)
    check_profile(Profile.DEV, default_dev_settings(repo), paths, repo)
    assert paths.root == repo / ".dev-data"


def test_t_dev_01_dev_refuses_real_folder(
    repo: Path, tmp_path: Path, clean_env: dict[str, str]
) -> None:
    settings = default_dev_settings(repo).model_copy(
        update={"allowed_folders": [repo / "fixtures" / "synthetic", tmp_path / "Documents"]}
    )
    paths = resolve_paths(Profile.DEV, clean_env, repo)
    with pytest.raises(ProfileViolation, match="hors du dépôt"):
        check_profile(Profile.DEV, settings, paths, repo)


def test_t_dev_01_dev_refuses_parent_traversal(repo: Path, clean_env: dict[str, str]) -> None:
    settings = default_dev_settings(repo).model_copy(
        update={"allowed_folders": [repo / "fixtures" / ".." / ".." / "elsewhere"]}
    )
    with pytest.raises(ProfileViolation):
        check_profile(Profile.DEV, settings, resolve_paths(Profile.DEV, clean_env, repo), repo)


def test_dev_refuses_non_mock_gateways(repo: Path, clean_env: dict[str, str]) -> None:
    settings = Settings(
        default_gateway="local",
        gateways={"local": GatewayConfig(type="openai", base_url="http://localhost:1", model="m")},
    )
    with pytest.raises(ProfileViolation, match="passerelles fictives"):
        check_profile(Profile.DEV, settings, resolve_paths(Profile.DEV, clean_env, repo), repo)


@pytest.mark.parametrize(
    "env",
    [
        {"TERM_PROGRAM": "vscode"},
        {"TERM_PROGRAM": "VSCode"},
        {"VSCODE_PID": "1234"},
        {"VSCODE_IPC_HOOK_CLI": "vscode-ipc.sock"},
        {"CLAUDECODE": "1"},
        {"CLAUDE_CODE_ENTRYPOINT": "cli"},
    ],
)
def test_t_dev_02_real_refused_from_coding_assistant(env: dict[str, str]) -> None:
    assert coding_assistant_markers(env)
    with pytest.raises(ProfileViolation, match="VS Code ou Claude Code"):
        ensure_real_allowed_here(env)


def test_t_dev_02_real_allowed_from_plain_terminal(clean_env: dict[str, str]) -> None:
    ensure_real_allowed_here({**clean_env, "TERM_PROGRAM": "WindowsTerminal"})


def test_real_paths_follow_override(clean_env: dict[str, str], repo: Path) -> None:
    paths = resolve_paths(Profile.REAL, clean_env, repo)
    assert paths.root == Path(clean_env["TANCREDE_HOME"])
    assert paths.config_file.name == "config.toml"


def test_real_data_never_inside_repo(repo: Path) -> None:
    env = {"TANCREDE_HOME": str(repo / "inside")}
    paths = resolve_paths(Profile.REAL, env, repo)
    with pytest.raises(ProfileViolation, match="dans le dépôt"):
        check_profile(Profile.REAL, default_dev_settings(repo), paths, repo)


def test_real_default_path_is_platform_user_data_dir(repo: Path) -> None:
    root = resolve_paths(Profile.REAL, {}, repo).root
    assert root.name == "Tancrede"
    assert root.is_absolute()


@pytest.mark.parametrize(
    ("environ", "has_repo", "expected"),
    [
        ({}, True, "dev"),
        ({}, False, "real"),  # an installed package can never run `dev`
        ({"TANCREDE_PROFILE": "real"}, True, "real"),
        ({"TANCREDE_PROFILE": "dev"}, False, "dev"),
    ],
)
def test_default_profile(environ: dict[str, str], has_repo: bool, expected: str) -> None:
    assert default_profile(environ, Path("repo") if has_repo else None) == expected


def test_dev_without_checkout_suggests_real(clean_env: dict[str, str]) -> None:
    with pytest.raises(ProfileViolation, match="--profile real"):
        resolve_paths(Profile.DEV, clean_env, None)


def test_t_tame_04_dev_needs_a_safe_tame_home(
    repo: Path, clean_env: dict[str, str], tmp_path: Path
) -> None:
    paths = resolve_paths(Profile.DEV, clean_env, repo)
    base = default_dev_settings(repo)
    for home in (None, Path.home() / ".local" / "share" / "tame"):
        settings = base.model_copy(update={"tasks": TasksConfig(store="tame", tame_home=home)})
        with pytest.raises(ProfileViolation):
            check_profile(Profile.DEV, settings, paths, repo)
    safe = base.model_copy(update={"tasks": TasksConfig(store="tame", tame_home=tmp_path)})
    check_profile(Profile.DEV, safe, paths, repo)
