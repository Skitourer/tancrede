"""Colours and font of the window (SPEC §2 item 15), stored in the profile directory.

Values are validated (hex colours, plain font names, bounded size) before being put
in a Qt style sheet, so a hand-edited file cannot inject style rules.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

log = logging.getLogger(__name__)

FILE_NAME = "appearance.json"
# Bundled with the app (SIL Open Font License, `assets/fonts/OFL-Inter.txt`): designed for
# screens, plain zero and aligned digits for times and counts (DECISIONS W4-12).
HOUSE_FONT = "Inter"
# House font until W4-12; its slashed zero read badly. Saved appearances move to Inter.
FORMER_HOUSE_FONT = "Atkinson Hyperlegible"
MONO_FONT = "Atkinson Hyperlegible Mono"  # terminal style, same family and licence
# The open-mode warning stays red in every theme: it must stand out (SPEC §4).
OPEN_MODE_RED = "#b3261e"
COLOUR = r"^#[0-9a-fA-F]{6}$"
FONT_NAME = r"^[\w .\-]*$"  # letters, digits, spaces, dots and dashes; "" = system font
COLOUR_FIELDS = (
    "background",
    "surface",
    "text",
    "user_bubble",
    "assistant_bubble",
    "accent",
    "outline",
)
PRESET_FIELDS = {"font_family", *COLOUR_FIELDS}  # a preset is the whole look, font included


class Appearance(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    # Default: "soft sage" (linen ground, assistant without bubble, no hard borders).
    font_family: str = Field(default=HOUSE_FONT, pattern=FONT_NAME, max_length=80)
    font_size: int = Field(default=11, ge=8, le=28)
    background: str = Field(default="#f3f1eb", pattern=COLOUR)
    surface: str = Field(default="#ffffff", pattern=COLOUR)
    text: str = Field(default="#34403a", pattern=COLOUR)
    user_bubble: str = Field(default="#dde8e1", pattern=COLOUR)
    assistant_bubble: str = Field(default="#f3f1eb", pattern=COLOUR)
    accent: str = Field(default="#3f6b5a", pattern=COLOUR)
    outline: str = Field(default="#e2ded4", pattern=COLOUR)
    terminal: bool = False  # conversation shown as in a terminal, with any theme
    timestamps: bool = False  # time of each message, full date when older than today
    load_indicator: bool = True  # cognitive load pill in the status bar (SPEC §14)
    language: Literal["auto", "fr", "en"] = "auto"  # "auto": as in config.toml


PRESETS: dict[str, Appearance] = {
    "light": Appearance(),
    "dark": Appearance(
        background="#1f2623",
        surface="#29322e",
        text="#dfe6e1",
        user_bubble="#34463e",
        assistant_bubble="#1f2623",
        accent="#8dbba6",
        outline="#36423c",
    ),
    "linen": Appearance(
        background="#f7f3ec",
        surface="#ffffff",
        text="#3a332c",
        user_bubble="#f1dfd2",
        assistant_bubble="#ffffff",
        accent="#a8553a",
        outline="#e7dfd3",
    ),
    "sepia": Appearance(
        background="#f4ecd8",
        surface="#fbf6ea",
        text="#3b3024",
        user_bubble="#e6d3ad",
        assistant_bubble="#fbf6ea",
        accent="#8a5a2b",
        outline="#e3d6b8",
    ),
    "blue": Appearance(
        background="#f6f7f9",
        surface="#ffffff",
        text="#1d2228",
        user_bubble="#dbe8ff",
        assistant_bubble="#ffffff",
        accent="#2f6fdf",
        outline="#d5dbe3",
    ),
}


def load_appearance(directory: Path) -> Appearance:
    """Saved appearance, or the default one when absent or invalid (logged, not fatal)."""
    path = directory / FILE_NAME
    if not path.is_file():
        return Appearance()
    try:
        appearance = Appearance.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, ValidationError):
        log.warning("appearance.invalid", extra={"code": FILE_NAME})
        return Appearance()
    if appearance.font_family == FORMER_HOUSE_FONT:
        return appearance.model_copy(update={"font_family": HOUSE_FONT})
    return appearance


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


def mix(colour: str, other: str, share: float) -> str:
    """`colour` moved towards `other` by `share` (0 to 1), for hover shades.

    Moving towards the text colour works in light and dark themes alike.
    """
    first = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    second = [int(other[i : i + 2], 16) for i in (1, 3, 5)]
    channels = (round(a + (b - a) * share) for a, b in zip(first, second, strict=True))
    return "#" + "".join(f"{value:02x}" for value in channels)


def stylesheet(a: Appearance) -> str:
    """Colours only: the font is the application font (see `shell.apply_appearance`).

    A font in the style sheet is not used by Windows to size menu items, so labels
    and shortcuts overlapped ("ApparenceCtrl+,").
    """
    return f"""
QWidget {{ background: {a.background}; color: {a.text}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {a.background}; border: none; }}
QPlainTextEdit, QLineEdit, QTextBrowser, QListWidget, QTreeWidget, QSpinBox, QComboBox {{
    background: {a.surface}; color: {a.text}; border: 1px solid {a.outline};
    border-radius: 10px; padding: 4px 6px;
}}
QPlainTextEdit:focus, QLineEdit:focus {{ border: 1px solid {a.accent}; }}
QPlainTextEdit#prompt {{ border-radius: 18px; padding: 8px 12px; }}
QFrame#userBubble {{ background: {a.user_bubble}; border-radius: 16px; }}
QFrame#assistantBubble {{
    background: {a.assistant_bubble}; border-radius: 14px; {_outline_if_card(a)}
}}
QFrame#proposalCard {{
    background: {a.surface}; border: 1px solid {a.outline}; border-radius: 14px;
}}
QFrame#userBubble QLabel, QFrame#assistantBubble QLabel, QFrame#proposalCard QLabel {{
    background: transparent; border: none;
}}
QPushButton {{
    background: {a.accent}; color: {contrast(a.accent)}; border: none; border-radius: 16px;
    padding: 6px 16px; min-height: 22px;
}}
QPushButton:hover {{ background: {mix(a.accent, a.text, 0.3)}; }}
QPushButton#secondary {{ background: {a.outline}; color: {a.text}; }}
QPushButton#secondary:hover {{ background: {mix(a.outline, a.text, 0.2)}; }}
QPushButton:disabled {{ background: {a.outline}; color: {a.text}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {a.outline}; border-radius: 3px; }}
QScrollBar::handle:vertical {{ min-height: 32px; }}
QScrollBar::handle:horizontal {{ min-width: 32px; }}
QScrollBar::handle:hover {{ background: {mix(a.outline, a.text, 0.35)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenuBar, QStatusBar {{ background: {a.background}; color: {a.text}; }}
QStatusBar::item {{ border: none; }}
QMenu {{ background: {a.surface}; color: {a.text}; border: 1px solid {a.outline}; }}
QMenu::item {{ padding: 5px 32px 5px 16px; border-radius: 6px; }}
QMenuBar::item {{ padding: 4px 10px; border-radius: 6px; }}
QMenu::item:selected, QMenuBar::item:selected {{
    background: {a.user_bubble}; color: {a.text};
}}
QListWidget#commandList::item {{ padding: 3px 6px; border-radius: 6px; }}
QListWidget#commandList::item:selected {{ background: {a.user_bubble}; color: {a.text}; }}
QLabel#modeIndicator {{ border-radius: 9px; padding: 2px 10px; }}
QLabel#modeIndicator[mode="local"] {{ background: {a.user_bubble}; color: {a.text}; }}
QLabel#modeIndicator[mode="open"] {{ background: {OPEN_MODE_RED}; color: #ffffff; }}
QFrame#modeDetails {{ background: {a.surface}; border: 1px solid {a.outline}; }}
QFrame#modeDetails QLabel {{ background: {a.surface}; padding: 4px; }}
{_terminal_rules(a) if a.terminal else ""}"""


def _terminal_rules(a: Appearance) -> str:
    """Terminal style: monospace, no bubbles or rounded shapes, framed buttons.

    The font family is set here, scoped to the conversation: with an application style
    sheet, a font set on a parent widget does not reach the messages added later.
    """
    chat = "QWidget#chatView"
    return f"""
{chat} QLabel, {chat} QPlainTextEdit {{ font-family: "{MONO_FONT}"; }}
{chat} QFrame#userBubble, {chat} QFrame#assistantBubble {{
    background: transparent; border: none; border-radius: 0;
}}
{chat} QFrame#proposalCard {{
    background: transparent; border: 1px solid {a.outline}; border-radius: 0;
}}
{chat} QPushButton {{
    background: transparent; color: {a.accent}; border: 1px solid {a.accent}; border-radius: 0;
}}
{chat} QPushButton#secondary, {chat} QPushButton:disabled {{
    color: {a.text}; border: 1px solid {a.outline};
}}
{chat} QPushButton:hover {{ background: {a.user_bubble}; }}
{chat} QPlainTextEdit#prompt {{
    background: {a.background}; border: none; border-top: 1px solid {a.outline};
    border-radius: 0;
}}
"""


def _outline_if_card(a: Appearance) -> str:
    """A bubble with its own colour gets a thin outline; one on the ground has none."""
    return "" if a.assistant_bubble == a.background else f"border: 1px solid {a.outline};"
