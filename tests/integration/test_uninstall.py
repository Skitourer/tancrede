"""`tancrede uninstall`: fictitious data in a tmp `real` data folder, Linux shortcut in tmp."""

from __future__ import annotations

import logging
import zipfile
from datetime import date
from pathlib import Path

import pytest

from tancrede.adapters.desktop_shortcut import create_shortcut, shortcut_path
from tancrede.app import uninstall
from tancrede.app.cli import main
from tancrede.i18n import t
from tests.helpers_app import open_app, write_config
from tests.integration.test_config_command import ScriptedConsole

TODAY = date(2027, 3, 10)
UV_PREFIX = "/home/someone/.local/share/uv/tools/tancrede"


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    """A `real` data folder filled by a real session, plus the files settings write."""
    home = tmp_path / "TancredeHome"
    write_config(home)
    ctx = open_app(home)
    ctx.notes.create("Fictitious note about the Orion bench.")
    ctx.close()
    for handler in list(logging.getLogger("tancrede").handlers):  # release the log file
        logging.getLogger("tancrede").removeHandler(handler)
        handler.close()
    (home / "appearance.json").write_text("{}", encoding="utf-8")
    (home / "connector_offers.json").write_text("[]", encoding="utf-8")
    (home / "config.toml.20270301-101500.bak").write_text("", encoding="utf-8")
    environ = {"TANCREDE_HOME": str(home), "HOME": str(tmp_path / "person")}
    create_shortcut(environ, "linux", Path("/usr/bin/tancrede-ui"), "Assistant")
    return environ


def _run(env: dict[str, str], answers: list[str], keep_data: bool = False) -> ScriptedConsole:
    console = ScriptedConsole(answers)
    console.status = uninstall.run_uninstall(  # type: ignore[attr-defined]
        env, console, "linux", UV_PREFIX, Path(env["HOME"]), TODAY, keep_data=keep_data
    )
    return console


def _status(console: ScriptedConsole) -> int:
    return int(console.status)  # type: ignore[attr-defined]


def test_deletes_data_and_shortcut_after_the_word(env: dict[str, str]) -> None:
    home = Path(env["TANCREDE_HOME"])
    console = _run(env, ["non", "supprimer"])
    assert _status(console) == 0, console.output
    assert console.unused == []
    assert t("uninstall.count.notes", count=1) in console.output
    assert t("uninstall.untouched") in console.output
    assert not home.exists()
    assert not shortcut_path(env, "linux").exists()
    assert t("uninstall.done", command="uv tool uninstall tancrede") in console.output
    assert not list(Path(env["HOME"]).glob("*.zip"))


def test_backup_holds_the_data_before_deletion(env: dict[str, str]) -> None:
    console = _run(env, ["oui", "supprimer"])
    assert _status(console) == 0, console.output
    [backup] = Path(env["HOME"]).glob("*.zip")
    assert backup.name == "tancrede-sauvegarde-2027-03-10.zip"
    with zipfile.ZipFile(backup) as archive:
        names = set(archive.namelist())
    assert {"tancrede.db", "config.toml", "appearance.json", "logs/tancrede.log"} <= names
    assert not Path(env["TANCREDE_HOME"]).exists()


@pytest.mark.parametrize("word", ["", "oui", "Supprimer tout"])
def test_anything_but_the_word_deletes_nothing(env: dict[str, str], word: str) -> None:
    home = Path(env["TANCREDE_HOME"])
    before = sorted(p.name for p in home.rglob("*"))
    console = _run(env, ["non", word])
    assert _status(console) == 1
    assert t("uninstall.cancelled") in console.output
    assert sorted(p.name for p in home.rglob("*")) == before
    assert shortcut_path(env, "linux").is_file()


def test_foreign_files_and_their_folder_are_kept(env: dict[str, str]) -> None:
    home = Path(env["TANCREDE_HOME"])
    (home / "my-own-notes.md").write_text("mine", encoding="utf-8")
    (home / "logs" / "other.log").write_text("other", encoding="utf-8")
    (home / "Projects").mkdir()
    console = _run(env, ["non", "supprimer"])
    assert _status(console) == 0
    assert t("uninstall.foreign", count=3) in console.output
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*")) == [
        "Projects",
        "logs",
        "logs/other.log",
        "my-own-notes.md",
    ]
    assert t("uninstall.left", path=home, count=3) in console.output


def test_keep_data_removes_only_the_shortcut(env: dict[str, str]) -> None:
    home = Path(env["TANCREDE_HOME"])
    console = _run(env, ["supprimer"], keep_data=True)
    assert _status(console) == 0 and console.unused == []
    assert (home / "tancrede.db").is_file()
    assert not shortcut_path(env, "linux").exists()


def test_refused_from_a_coding_terminal(env: dict[str, str]) -> None:
    console = _run({**env, "CLAUDECODE": "1"}, ["non", "supprimer"])
    assert _status(console) == 2
    assert console.unused == ["non", "supprimer"]  # nothing asked
    assert (Path(env["TANCREDE_HOME"]) / "tancrede.db").is_file()


def test_needs_an_interactive_terminal(env: dict[str, str]) -> None:
    console = ScriptedConsole(["supprimer"], interactive=False)
    status = uninstall.run_uninstall(env, console, "linux", UV_PREFIX, Path(env["HOME"]), TODAY)
    assert status == 2 and t("uninstall.needs_terminal") in console.output
    assert (Path(env["TANCREDE_HOME"]) / "tancrede.db").is_file()


def test_data_in_use_deletes_nothing(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    home = Path(env["TANCREDE_HOME"])
    real_unlink = Path.unlink

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path.name == "tancrede.db":
            raise PermissionError
        real_unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    console = _run(env, ["non", "supprimer"])
    assert _status(console) == 1 and t("uninstall.locked") in console.output
    assert (home / "config.toml").is_file() and (home / "logs" / "tancrede.log").is_file()


def test_a_file_in_use_after_the_database_is_reported(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    home = Path(env["TANCREDE_HOME"])
    real_unlink = Path.unlink

    def unlink(path: Path, missing_ok: bool = False) -> None:
        if path.name == "tancrede.log":
            raise PermissionError
        real_unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    console = _run(env, ["non", "supprimer"])
    assert _status(console) == 1
    assert t("uninstall.partial", count=1, path=home) in console.output
    assert not (home / "tancrede.db").exists() and (home / "logs" / "tancrede.log").is_file()


def test_database_is_deleted_first(env: dict[str, str]) -> None:
    owned = uninstall.survey(Path(env["TANCREDE_HOME"])).owned
    assert owned[0].name == "tancrede.db"


def test_no_data_folder(tmp_path: Path) -> None:
    env = {"TANCREDE_HOME": str(tmp_path / "missing"), "HOME": str(tmp_path)}
    console = _run(env, ["supprimer"])
    assert _status(console) == 0 and console.unused == []  # no backup question
    assert t("uninstall.no_data", path=tmp_path / "missing") in console.output


def test_count_rows_of_an_unreadable_file(tmp_path: Path) -> None:
    broken = tmp_path / "tancrede.db"
    broken.write_text("not a database", encoding="utf-8")
    assert uninstall.count_rows(broken) == {}
    assert uninstall.count_rows(tmp_path / "absent.db") == {}


@pytest.mark.parametrize(
    ("prefix", "command"),
    [
        (UV_PREFIX, "uv tool uninstall tancrede"),
        (r"C:\Users\someone\AppData\Roaming\uv\tools\tancrede", "uv tool uninstall tancrede"),
        ("/home/someone/venv", "pip uninstall tancrede"),
    ],
)
def test_program_command(prefix: str, command: str) -> None:
    assert uninstall.program_command(prefix) == command


def test_command_line_is_for_the_real_profile(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--profile", "dev", "uninstall"], environ=env) == 2
    assert t("uninstall.real_only") in capsys.readouterr().err
    assert (Path(env["TANCREDE_HOME"]) / "tancrede.db").is_file()
