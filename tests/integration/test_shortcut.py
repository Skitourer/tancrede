"""`tancrede shortcut`: Start menu shortcut (Windows) or desktop entry (Linux), in tmp."""

from __future__ import annotations

import importlib
import struct
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from tancrede.adapters import desktop_shortcut as shortcut
from tancrede.app import cli
from tancrede.i18n import t
from tancrede.ui import identity


def _nowhere(name: str) -> str | None:
    return None


def _linux_env(tmp_path: Path) -> dict[str, str]:
    return {"HOME": str(tmp_path / "home")}


def test_paths_per_platform(tmp_path: Path) -> None:
    windows = shortcut.shortcut_path({"APPDATA": str(tmp_path)}, "win32")
    assert windows == tmp_path / "Microsoft/Windows/Start Menu/Programs/Tancrède.lnk"
    linux = shortcut.shortcut_path(_linux_env(tmp_path), "linux")
    assert linux == tmp_path / "home/.local/share/applications/tancrede.desktop"
    xdg = shortcut.shortcut_path({"XDG_DATA_HOME": str(tmp_path / "data")}, "linux")
    assert xdg == tmp_path / "data/applications/tancrede.desktop"


@pytest.mark.parametrize(("platform", "variable"), [("win32", "APPDATA"), ("linux", "HOME")])
def test_missing_folder_variable_is_an_error(platform: str, variable: str) -> None:
    with pytest.raises(shortcut.ShortcutError) as error:
        shortcut.shortcut_path({}, platform)
    assert variable in str(error.value)


def test_launcher_next_to_the_command_first(tmp_path: Path) -> None:
    (tmp_path / "tancrede-ui.exe").write_text("", encoding="utf-8")
    found = shortcut.launcher_path(str(tmp_path / "tancrede.exe"), "win32", _nowhere)
    assert found == tmp_path / "tancrede-ui.exe"


def test_launcher_on_path_then_error(tmp_path: Path) -> None:
    command = str(tmp_path / "tancrede")
    on_path = shortcut.launcher_path(command, "linux", lambda name: f"/opt/bin/{name}")
    assert on_path == Path("/opt/bin/tancrede-ui")
    with pytest.raises(shortcut.ShortcutError, match="uv tool install"):
        shortcut.launcher_path(command, "linux", _nowhere)


def test_linux_desktop_entry_created_and_removed(tmp_path: Path) -> None:
    env = _linux_env(tmp_path)
    launcher = Path("/home/someone/.local/bin/tancrede-ui")
    path = shortcut.create_shortcut(env, "linux", launcher, "Assistant")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("[Desktop Entry]\n")
    assert f'Exec="{launcher}"' in text and "Terminal=false" in text
    assert f"Icon={shortcut.LINUX_ICON}" in text and shortcut.LINUX_ICON.is_file()
    assert "Name=Tancrède" in text and "Comment=Assistant" in text
    assert shortcut.remove_shortcut(env, "linux") == path and not path.exists()
    assert shortcut.remove_shortcut(env, "linux") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shell links")
def test_windows_link_targets_the_launcher_with_the_app_id(tmp_path: Path) -> None:
    env = {"APPDATA": str(tmp_path)}
    launcher = tmp_path / "bin" / "tancrede-ui.exe"
    path = shortcut.create_shortcut(env, "win32", launcher, "Assistant")
    pythoncom: Any = importlib.import_module("pythoncom")
    shell: Any = importlib.import_module("win32com.shell.shell")
    propsys: Any = importlib.import_module("win32com.propsys.propsys")
    pscon: Any = importlib.import_module("win32com.propsys.pscon")
    link: Any = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    assert Path(link.GetPath(0)[0]) == launcher
    assert link.GetIconLocation()[0] == str(shortcut.WINDOWS_ICON)
    store: Any = link.QueryInterface(propsys.IID_IPropertyStore)
    assert store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == identity.WINDOWS_APP_ID
    assert shortcut.remove_shortcut(env, "win32") == path and not path.exists()


def test_app_id_matches_the_window() -> None:
    assert shortcut.WINDOWS_APP_ID == identity.WINDOWS_APP_ID


def test_windows_icon_holds_every_png_size() -> None:
    data = shortcut.WINDOWS_ICON.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, len(identity.ICON_SIZES))
    for index, size in enumerate(identity.ICON_SIZES):
        entry = struct.unpack("<BBBBHHII", data[6 + 16 * index : 22 + 16 * index])
        png = (identity.ASSETS / "icons" / f"tancrede-{size}.png").read_bytes()
        assert entry[0] == size % 256 and data[entry[7] : entry[7] + entry[6]] == png


def test_command_creates_then_removes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {"APPDATA": str(tmp_path), "HOME": str(tmp_path / "home")}
    launcher = tmp_path / "bin" / "tancrede-ui"

    def fake_launcher(command: str, platform: str) -> Path:
        return launcher

    monkeypatch.setattr(cli, "launcher_path", fake_launcher)
    assert cli.main(["shortcut"], environ=env) == 0
    path = shortcut.shortcut_path(env, sys.platform)
    assert path.is_file()
    assert t("shortcut.created", path=path) in capsys.readouterr().out
    assert cli.main(["shortcut", "--remove"], environ=env) == 0
    assert not path.exists()
    assert t("shortcut.removed", path=path) in capsys.readouterr().out
    assert cli.main(["shortcut", "--remove"], environ=env) == 0
    assert t("shortcut.none") in capsys.readouterr().out


def test_command_reports_a_missing_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shortcut.shutil, "which", _nowhere)
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "tancrede")])
    env = {"APPDATA": str(tmp_path), "HOME": str(tmp_path / "home")}
    assert cli.main(["shortcut"], environ=env) == 1
    assert "uv tool install tancrede" in capsys.readouterr().err
    assert not shortcut.shortcut_path(env, sys.platform).exists()


def test_ui_main_opens_the_desktop_app(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Sequence[str] | None] = []

    def fake_main(argv: Sequence[str] | None = None) -> int:
        calls.append(argv)
        return 0

    monkeypatch.setattr(cli, "main", fake_main)
    assert cli.ui_main() == 0
    assert calls == [["ui"]]


def test_ui_main_starts_without_console_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    # Bug: the Windows GUI launcher (pythonw) has no console, so sys.stdout is None and the
    # terminal set-up crashed before any window, leaving no trace.
    import tancrede.ui.app as ui_app

    opened: list[tuple[object, ...]] = []

    def fake_run_ui(*args: object) -> int:
        opened.append(args)
        return 0

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(ui_app, "run_ui", fake_run_ui)
    assert cli.ui_main() == 0
    assert len(opened) == 1


def test_ui_main_shows_an_unexpected_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    import tancrede.ui.app as ui_app

    shown: list[Exception] = []

    def broken_main(argv: Sequence[str] | None = None) -> int:
        raise RuntimeError("fictitious failure")

    monkeypatch.setattr(cli, "main", broken_main)
    monkeypatch.setattr(ui_app, "show_startup_failure", shown.append)
    assert cli.ui_main() == 1
    assert [type(error) for error in shown] == [RuntimeError]
