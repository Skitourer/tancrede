"""Start menu shortcut (Windows) or desktop entry (Linux) that opens the app.

The shortcut starts `tancrede-ui`, the GUI script of the package (no console window on
Windows), installed next to the `tancrede` command by `uv tool install` or `pip`. It
only writes one file in the person's own menu folder, never anything needing admin
rights (DECISIONS W4-06).
"""

from __future__ import annotations

import importlib
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from tancrede.domain.errors import TancredeError

LAUNCHER = "tancrede-ui"
APP_NAME = "Tancrède"
LINUX_FILE = "tancrede.desktop"
ICONS = Path(__file__).resolve().parents[1] / "ui" / "assets" / "icons"
WINDOWS_ICON = ICONS / "tancrede.ico"
LINUX_ICON = ICONS / "tancrede-256.png"
# Same id as the running window (ui/identity.py), so a pinned shortcut and the
# window share one taskbar button.
WINDOWS_APP_ID = "Skitourer.Tancrede"


class ShortcutError(TancredeError):
    """The shortcut cannot be created or removed."""


def is_windows(platform: str) -> bool:
    return platform == "win32"


def launcher_path(
    command: str, platform: str, which: Callable[[str], str | None] | None = None
) -> Path:
    """The `tancrede-ui` launcher: next to the running `tancrede` command, else on PATH."""
    name = LAUNCHER + (".exe" if is_windows(platform) else "")
    sibling = Path(command).resolve().parent / name
    if sibling.is_file():
        return sibling
    found = (which or shutil.which)(LAUNCHER)
    if found is None:
        raise ShortcutError("shortcut_no_launcher", launcher=LAUNCHER)
    return Path(found)


def shortcut_path(environ: Mapping[str, str], platform: str) -> Path:
    """Where the shortcut goes: the person's Start menu, or their applications folder."""
    if is_windows(platform):
        appdata = environ.get("APPDATA")
        if not appdata:
            raise ShortcutError("shortcut_no_folder", variable="APPDATA")
        programs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return programs / f"{APP_NAME}.lnk"
    data_home = environ.get("XDG_DATA_HOME")
    if not data_home:
        home = environ.get("HOME")
        if not home:
            raise ShortcutError("shortcut_no_folder", variable="HOME")
        data_home = str(Path(home) / ".local" / "share")
    return Path(data_home) / "applications" / LINUX_FILE


def desktop_entry(launcher: Path, icon: Path, comment: str) -> str:
    """A freedesktop.org desktop entry starting the launcher."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        f"Comment={comment}\n"
        f'Exec="{launcher}"\n'
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Office;Utility;\n"
        "StartupWMClass=tancrede\n"
    )


def create_shortcut(
    environ: Mapping[str, str], platform: str, launcher: Path, comment: str
) -> Path:
    """Write (or replace) the shortcut; returns its path."""
    path = shortcut_path(environ, platform)
    path.parent.mkdir(parents=True, exist_ok=True)
    if is_windows(platform):
        _write_windows_link(path, launcher, comment)
    else:
        path.write_text(desktop_entry(launcher, LINUX_ICON, comment), encoding="utf-8")
    return path


def remove_shortcut(environ: Mapping[str, str], platform: str) -> Path | None:
    """Delete the shortcut this module wrote; None when there was none."""
    path = shortcut_path(environ, platform)
    if not path.is_file():
        return None
    path.unlink()
    return path


def _write_windows_link(path: Path, launcher: Path, comment: str) -> None:
    # pywin32 is untyped: its modules are loaded by name, objects are `Any`.
    pythoncom: Any = importlib.import_module("pythoncom")
    shell: Any = importlib.import_module("win32com.shell.shell")
    propsys: Any = importlib.import_module("win32com.propsys.propsys")
    pscon: Any = importlib.import_module("win32com.propsys.pscon")
    pythoncom.CoInitialize()
    link: Any = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    link.SetPath(str(launcher))
    link.SetWorkingDirectory(str(launcher.parent))
    link.SetIconLocation(str(WINDOWS_ICON), 0)
    link.SetDescription(comment)
    store: Any = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(WINDOWS_APP_ID))
    store.Commit()
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 0)
