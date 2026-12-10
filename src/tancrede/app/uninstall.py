"""`tancrede uninstall`: remove what Tancrède created on this computer (DECISIONS W4-07).

Only the `real` profile, never from a coding-assistant terminal (T-DEV-02), always after
the person types a confirmation word. Only files Tancrède writes itself are deleted; the
data folder goes only once empty, so a `TANCREDE_HOME` pointing at a shared folder never
loses anything else. The program itself is removed by uv or pip afterwards: on Windows a
running executable cannot delete itself.
"""

from __future__ import annotations

import re
import sqlite3
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from tancrede.adapters.desktop_shortcut import ShortcutError, remove_shortcut, shortcut_path
from tancrede.app.about import InstallKind, install_kind
from tancrede.app.config_commands import YES_ANSWERS, Console
from tancrede.app.terminal import Tone
from tancrede.config.profiles import ensure_real_allowed_here, real_root
from tancrede.domain.errors import TancredeError
from tancrede.i18n import t

DATABASE = "tancrede.db"
# Files Tancrède writes in its data folder: database (and SQLite's WAL files), the
# configuration and its backups (`.bak`, `.<stamp>.bak`), appearance, connector offers.
OWNED_FILE = re.compile(
    r"tancrede\.db(-wal|-shm|-journal)?"
    r"|config\.toml(\.\d{8}-\d{6})?(\.bak)?"
    r"|appearance\.json|connector_offers\.json"
)
LOGS = "logs"
OWNED_LOG = re.compile(r"tancrede\.log(\.\d+)?")
# What the summary counts, in this order: table name, message key.
COUNTED = (
    ("notes", "notes"),
    ("projects", "projects"),
    ("tasks", "tasks"),
    ("conversations", "conversations"),
    ("memory_facts", "memory"),
)


@dataclass(frozen=True)
class DataFolder:
    """What the data folder holds: files Tancrède wrote, and anything else."""

    root: Path
    owned: tuple[Path, ...]
    foreign: tuple[Path, ...]

    @property
    def size(self) -> int:
        return sum(path.stat().st_size for path in self.owned)


def survey(root: Path) -> DataFolder:
    """Sort the data folder's entries into owned files and foreign entries."""
    owned: list[Path] = []
    foreign: list[Path] = []
    if not root.is_dir():
        return DataFolder(root, (), ())
    for entry in sorted(root.iterdir()):
        if entry.is_file() and OWNED_FILE.fullmatch(entry.name):
            owned.append(entry)
        elif entry.is_dir() and entry.name == LOGS:
            for log in sorted(entry.iterdir()):
                (owned if log.is_file() and OWNED_LOG.fullmatch(log.name) else foreign).append(log)
        else:
            foreign.append(entry)
    # The database first: if Tancrède is still open it is locked, and nothing is deleted.
    owned.sort(key=lambda path: not path.name.startswith(DATABASE))
    return DataFolder(root, tuple(owned), tuple(foreign))


def count_rows(database: Path) -> dict[str, int]:
    """Rows per counted table, read without changing the database; {} if unreadable."""
    if not database.is_file():
        return {}
    counts: dict[str, int] = {}
    try:
        # `immutable`: no lock and no `-wal`/`-shm` file created, so looking changes nothing.
        uri = f"{database.resolve().as_uri()}?mode=ro&immutable=1"
        connection = sqlite3.connect(uri, uri=True)
    except sqlite3.Error:
        return {}
    try:
        for table, key in COUNTED:
            try:
                row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()  # noqa: S608  (fixed names)
            except sqlite3.Error:
                continue
            counts[key] = int(row[0])
    finally:
        connection.close()
    return counts


def write_backup(folder: DataFolder, home: Path, today: date) -> Path:
    """Zip the owned files (paths relative to the data folder) into the home folder."""
    target = home / f"{t('uninstall.backup_name')}-{today.isoformat()}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in folder.owned:
            archive.write(path, path.relative_to(folder.root))
    return target


def delete_owned(folder: DataFolder) -> list[Path]:
    """Delete the owned files, then the logs and data folders if empty; returns the files
    that could not be deleted. The database goes first: if it is locked (Tancrède still
    open), nothing else is touched."""
    failed: list[Path] = []
    for path in folder.owned:
        try:
            path.unlink()
        except PermissionError:
            if path == folder.owned[0]:  # nothing deleted yet: stop there
                return list(folder.owned)
            failed.append(path)
    for directory in (folder.root / LOGS, folder.root):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    return failed


def program_command(prefix: str) -> str:
    """The command that removes the program: uv for `uv tool install`, else pip."""
    if install_kind(prefix, None) is InstallKind.UV_TOOL:
        return "uv tool uninstall tancrede"
    return "pip uninstall tancrede"


def run_uninstall(
    environ: Mapping[str, str],
    console: Console,
    platform: str,
    prefix: str,
    home: Path,
    today: date,
    keep_data: bool = False,
) -> int:
    """Interactive removal; returns the exit status."""
    try:
        ensure_real_allowed_here(environ)
    except TancredeError as exc:
        console.say(t("uninstall.refused", message=exc), Tone.ERROR)
        return 2
    if not console.interactive():
        console.say(t("uninstall.needs_terminal"), Tone.ERROR)
        return 2
    folder = survey(real_root(environ))
    shortcut = _existing_shortcut(environ, platform)
    _describe(console, folder, shortcut, keep_data)
    if not keep_data and folder.owned and _ask_yes(console, "uninstall.backup_question"):
        console.say(t("uninstall.backup_done", path=write_backup(folder, home, today)), Tone.OK)
    word = t("uninstall.word")
    if console.ask(t("uninstall.confirm_question", word=word)).strip().lower() != word:
        console.say(t("uninstall.cancelled"), Tone.WARN)
        return 1
    if shortcut is not None:
        remove_shortcut(environ, platform)
    if not keep_data:
        failed = delete_owned(folder)
        if failed and failed == list(folder.owned):
            console.say(t("uninstall.locked"), Tone.ERROR)
            return 1
        if failed:
            console.say(t("uninstall.partial", count=len(failed), path=folder.root), Tone.ERROR)
            return 1
        left = survey(folder.root).foreign
        if left:
            console.say(t("uninstall.left", path=folder.root, count=len(left)), Tone.WARN)
    console.say(t("uninstall.done", command=program_command(prefix)), Tone.OK)
    return 0


def _existing_shortcut(environ: Mapping[str, str], platform: str) -> Path | None:
    try:
        path = shortcut_path(environ, platform)
    except ShortcutError:
        return None
    return path if path.is_file() else None


def _describe(console: Console, folder: DataFolder, shortcut: Path | None, keep_data: bool) -> None:
    console.say(t("uninstall.intro"), Tone.TITLE)
    if not keep_data and folder.owned:
        counts = count_rows(folder.root / DATABASE)
        details = ", ".join(t(f"uninstall.count.{key}", count=n) for key, n in counts.items())
        size = max(1, round(folder.size / 1024))
        data = t("uninstall.data", path=folder.root, size=size, details=details or "-")
        console.say(data, Tone.WARN)
    elif not keep_data:
        console.say(t("uninstall.no_data", path=folder.root))
    if shortcut is not None:
        console.say(t("uninstall.shortcut", path=shortcut), Tone.WARN)
    if folder.foreign and not keep_data:
        console.say(t("uninstall.foreign", count=len(folder.foreign)), Tone.MUTED)
    console.say(t("uninstall.untouched"), Tone.MUTED)


def _ask_yes(console: Console, key: str) -> bool:
    return console.ask(t(key)).strip().lower() in YES_ANSWERS
