"""Settings › Folders and Settings › Index now: folders changed and indexed from the app."""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.app.folders import save_folders
from tancrede.config.profiles import Profile
from tancrede.domain.errors import ConfigError
from tancrede.persistence.index_repository import IndexRepository
from tancrede.ui.folders_dialog import FoldersDialog
from tancrede.ui.shell import DesktopShell
from tests.helpers_app import open_app, write_config


@pytest.fixture
def home(tmp_path: Path) -> Path:
    path = tmp_path / "home"
    write_config(path)
    return path


@pytest.fixture
def ctx(home: Path) -> Iterator[AppContext]:
    context = open_app(home)
    yield context
    context.close()


def _files(ctx: AppContext) -> set[str]:
    return {Path(p).name for p in IndexRepository(ctx.database).known_paths()}


def test_dialog_adds_and_removes_folders(tmp_path: Path, qtbot: QtBot) -> None:
    chosen = tmp_path / "Projects"
    dialog = FoldersDialog([tmp_path / "Notes"], [], chooser=lambda _parent, _title: str(chosen))
    qtbot.addWidget(dialog)
    dialog.add_folder(dialog.allowed_list)
    dialog.add_folder(dialog.allowed_list)  # twice: listed once
    assert dialog.allowed == [tmp_path / "Notes", chosen]
    dialog.allowed_list.setCurrentRow(0)
    dialog.remove_selected(dialog.allowed_list)
    assert dialog.allowed == [chosen] and dialog.excluded == []


def test_saving_folders_indexes_them_in_the_background(
    ctx: AppContext, home: Path, tmp_path: Path, qtbot: QtBot
) -> None:
    # Asked by the maintainer: change the folders from the app, not in config.toml.
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    assert shell.folders_action.isEnabled()
    notes = tmp_path / "Notes"
    (notes / "Archive").mkdir(parents=True)
    (notes / "orion.md").write_text("Orion bench booked on Thursday.", encoding="utf-8")
    (notes / "Archive" / "old.md").write_text("Old Orion plan.", encoding="utf-8")

    assert shell.save_folders([notes], [notes / "Archive"])
    qtbot.waitUntil(lambda: not shell.indexing, timeout=10_000)
    assert _files(ctx) == {"orion.md"}  # the previous folder left the index (R7)
    assert "1" in shell.statusBar().currentMessage()
    data = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    assert data["allowed_folders"] == [str(notes)]
    assert data["excluded_paths"] == [str(notes / "Archive")]
    assert (home / "config.toml.bak").is_file()


def test_index_now_reads_the_folders_again(ctx: AppContext, qtbot: QtBot) -> None:
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    shell.start_indexing()
    assert shell.indexing and not shell.index_action.isEnabled()
    qtbot.waitUntil(lambda: not shell.indexing, timeout=10_000)
    assert "orion_kickoff.md" in _files(ctx) and shell.index_action.isEnabled()


def test_damaged_config_is_left_as_is(home: Path, tmp_path: Path) -> None:
    config = home / "config.toml"
    damaged = config.read_text(encoding="utf-8").replace(
        "allowed_folders = [", "allowed_folders = [["
    )
    config.write_text(damaged, encoding="utf-8")
    with pytest.raises(ConfigError):
        save_folders(config, [tmp_path], [])
    assert config.read_text(encoding="utf-8") == damaged


def test_dev_folders_are_not_edited_from_the_app(qtbot: QtBot) -> None:
    from tancrede.app.bootstrap import bootstrap  # noqa: PLC0415

    ctx = bootstrap(Profile.DEV)
    try:
        shell = DesktopShell(ctx)
        qtbot.addWidget(shell)
        assert not shell.folders_action.isEnabled()
    finally:
        ctx.close()


def test_closing_the_window_stops_the_indexing(ctx: AppContext, qtbot: QtBot) -> None:
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)
    shell.start_indexing()
    token = shell._index_token  # pyright: ignore[reportPrivateUsage]
    shell.close()
    assert token is not None and token.cancelled
