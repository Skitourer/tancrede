"""Colours and font of the window (SPEC §2 item 15), stored in the profile directory.

Values are validated (hex colours, plain font names, bounded size) before being put
in a Qt style sheet, so a hand-edited file cannot inject style rules.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

log = logging.getLogger(__name__)

FILE_NAME = "appearance.json"
# Bundled with the app (SIL Open Font License, `assets/fonts/OFL.txt`): designed for
# legibility, it is the house font of the "sage" identity (DECISIONS W3-09).
HOUSE_FONT = "Atkinson Hyperlegible"
COLOUR = r"^#[0-9a-fA-F]{6}$"
FONT_NAME = r"^[\w .\-]*$"  # letters, digits, spaces, dots and dashes; "" = system font
COLOUR_FIELDS = ("background", "surface", "text", "user_bubble", "assistant_bubble", "accent")


class Appearance(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    # Default: the "sage" identity (linen ground, forest text, sage accent).
    font_family: str = Field(default=HOUSE_FONT, pattern=FONT_NAME, max_length=80)
    font_size: int = Field(default=11, ge=8, le=28)
    background: str = Field(default="#f3f1eb", pattern=COLOUR)
    surface: str = Field(default="#ffffff", pattern=COLOUR)
    text: str = Field(default="#26312c", pattern=COLOUR)
    user_bubble: str = Field(default="#dde8e1", pattern=COLOUR)
    assistant_bubble: str = Field(default="#ffffff", pattern=COLOUR)
    accent: str = Field(default="#3f6b5a", pattern=COLOUR)


PRESETS: dict[str, Appearance] = {
    "light": Appearance(),
    "dark": Appearance(
        background="#1e2622",
        surface="#2b3631",
        text="#e8eeea",
        user_bubble="#3e5c50",
        assistant_bubble="#2b3631",
        accent="#8dbba6",
    ),
    "sepia": Appearance(
        background="#f4ecd8",
        surface="#fbf6ea",
        text="#3b3024",
        user_bubble="#e6d3ad",
        assistant_bubble="#fbf6ea",
        accent="#8a5a2b",
    ),
    "blue": Appearance(
        background="#f6f7f9",
        surface="#ffffff",
        text="#1d2228",
        user_bubble="#dbe8ff",
        assistant_bubble="#ffffff",
        accent="#2f6fdf",
    ),
}


def load_appearance(directory: Path) -> Appearance:
    """Saved appearance, or the default one when absent or invalid (logged, not fatal)."""
    path = directory / FILE_NAME
    if not path.is_file():
        return Appearance()
    try:
        return Appearance.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, ValidationError):
        log.warning("appearance.invalid", extra={"code": FILE_NAME})
        return Appearance()


def save_appearance(directory: Path, appearance: Appearance) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    text = json.dumps(appearance.model_dump(), indent=2, ensure_ascii=False)
    (directory / FILE_NAME).write_text(text + "\n", encoding="utf-8")


def contrast(colour: str) -> str:
    """Black or white text, whichever reads better on `colour`.

    Approximate relative luminance with the ITU-R BT.709 weights.
    """
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "#000000" if luminance > 0.5 else "#ffffff"


def stylesheet(a: Appearance) -> str:
    """Colours only: the font is the application font (see `shell.apply_appearance`).

    A font in the style sheet is not used by Windows to size menu items, so labels
    and shortcuts overlapped ("ApparenceCtrl+,").
    """
    return f"""
QWidget {{ background: {a.background}; color: {a.text}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {a.background}; border: none; }}
QPlainTextEdit, QLineEdit, QTextBrowser, QListWidget, QTreeWidget, QSpinBox, QComboBox {{
    background: {a.surface}; color: {a.text}; border: 1px solid {a.accent}; border-radius: 6px;
}}
QFrame#userBubble {{ background: {a.user_bubble}; border-radius: 12px; }}
QFrame#assistantBubble, QFrame#proposalCard {{
    background: {a.assistant_bubble}; border-radius: 12px;
}}
QFrame#proposalCard {{ border: 1px solid {a.accent}; }}
QFrame#userBubble QLabel, QFrame#assistantBubble QLabel, QFrame#proposalCard QLabel {{
    background: transparent;
}}
QPushButton {{
    background: {a.accent}; color: {contrast(a.accent)}; border: none; border-radius: 6px;
    padding: 5px 14px;
}}
QPushButton:disabled {{ background: {a.surface}; color: {a.text}; }}
QMenuBar, QMenu, QStatusBar {{ background: {a.surface}; color: {a.text}; }}
QMenu::item {{ padding: 4px 32px 4px 16px; }}
QMenuBar::item {{ padding: 4px 10px; }}
QMenu::item:selected, QMenuBar::item:selected {{
    background: {a.accent}; color: {contrast(a.accent)};
}}
"""
