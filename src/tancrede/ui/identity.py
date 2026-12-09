"""Visual identity shipped with the app: house font and icon (DECISIONS W3-09)."""

from __future__ import annotations

import ctypes
import logging
import sys
from functools import cache
from pathlib import Path

from PySide6.QtGui import QFontDatabase, QIcon

log = logging.getLogger(__name__)

ASSETS = Path(__file__).parent / "assets"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
# Windows groups taskbar buttons by this id; without it the window shows Python's icon.
WINDOWS_APP_ID = "Skitourer.Tancrede"


@cache
def load_house_fonts() -> tuple[str, ...]:
    """Register the bundled fonts once; returns the families Qt now knows."""
    families: list[str] = []
    for path in sorted((ASSETS / "fonts").glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            log.warning("ui.font_not_loaded", extra={"code": path.name})
            continue
        families.extend(QFontDatabase.applicationFontFamilies(font_id))
    return tuple(dict.fromkeys(families))


def app_icon() -> QIcon:
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addFile(str(ASSETS / "icons" / f"tancrede-{size}.png"))
    return icon


def set_windows_app_id() -> None:
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
