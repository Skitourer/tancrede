"""Chat commands `/…` (SPEC §14): handled by code, without model.

Words are matched against the labels of the locale file, case and accents ignored,
so `/perso humour 2`, `/perso tutoiement vous` or `/perso concision bref` work.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from tancrede.domain.personality import HUMOUR_MAX, LEVELS, PRESETS, Dimension
from tancrede.domain.text import normalize
from tancrede.i18n import t


class CommandKind(StrEnum):
    HELP = "help"
    SHOW = "show"
    SET = "set"
    PRESET = "preset"
    NEUTRAL = "neutral"
    DEFAULT = "default"
    ON = "on"
    OFF = "off"
    UNDO = "undo"
    HISTORY = "history"
    NEW = "new"
    FORGET = "forget"
    INVALID = "invalid"  # message key in `error`, details in `params`


@dataclass(frozen=True)
class Command:
    kind: CommandKind
    dimension: Dimension | None = None
    value: str | int | None = None
    preset: str | None = None
    error: str = ""
    params: tuple[tuple[str, str], ...] = ()


def _words(key: str) -> set[str]:
    return {normalize(w) for w in t(key).replace(",", " ").split()}


def _is(word: str, key: str) -> bool:
    return normalize(word) in _words(key)


def find_dimension(word: str) -> Dimension | None:
    wanted = normalize(word)
    for dimension in Dimension:
        names = {dimension.value, normalize(t(f"personality.dimension.{dimension.value}"))}
        names |= _words(f"personality.aliases.{dimension.value}")
        if wanted in names:
            return dimension
    return None


def find_value(dimension: Dimension, text: str) -> str | int | None:
    wanted = normalize(text.strip())
    if dimension is Dimension.HUMOUR:
        return int(wanted) if wanted.isdigit() and int(wanted) <= HUMOUR_MAX else None
    for level in LEVELS[dimension]:
        label = normalize(t(f"personality.level.{dimension.value}.{level}"))
        if wanted in {level, label} or (wanted and label.startswith(wanted + " ")):
            return level
    return None


def allowed_values(dimension: Dimension) -> str:
    if dimension is Dimension.HUMOUR:
        return f"0 … {HUMOUR_MAX}"
    return ", ".join(t(f"personality.level.{dimension.value}.{lv}") for lv in LEVELS[dimension])


def _preset(word: str) -> str | None:
    wanted = normalize(word)
    for name in PRESETS:
        if wanted in {name, normalize(t(f"personality.preset.{name}"))}:
            return name
    return None


def _personality(rest: str) -> Command:
    words = rest.split()
    if not words:
        return Command(CommandKind.SHOW)
    first = words[0]
    simple = {
        "personality.words.neutral": CommandKind.NEUTRAL,
        "personality.words.default": CommandKind.DEFAULT,
        "personality.words.on": CommandKind.ON,
        "personality.words.off": CommandKind.OFF,
        "personality.words.undo": CommandKind.UNDO,
        "personality.words.history": CommandKind.HISTORY,
    }
    for key, kind in simple.items():
        if len(words) == 1 and _is(first, key):
            return Command(kind)
    if _is(first, "personality.words.preset") or (len(words) == 1 and _preset(first)):
        name = _preset(words[-1])
        if name is None:
            names = ", ".join(t(f"personality.preset.{p}") for p in PRESETS)
            return Command(
                CommandKind.INVALID, error="commands.bad_preset", params=(("names", names),)
            )
        return Command(CommandKind.PRESET, preset=name)
    dimension = find_dimension(first)
    if dimension is None:
        return Command(
            CommandKind.INVALID, error="commands.bad_dimension", params=(("word", first),)
        )
    value = find_value(dimension, " ".join(words[1:]))
    if value is None:
        return Command(
            CommandKind.INVALID,
            error="commands.bad_value",
            params=(
                ("dimension", t(f"personality.dimension.{dimension.value}")),
                ("values", allowed_values(dimension)),
            ),
        )
    return Command(CommandKind.SET, dimension=dimension, value=value)


def parse_command(message: str) -> Command | None:
    """None when the message is not a command (does not start with `/`)."""
    text = message.strip()
    if not text.startswith("/"):
        return None
    name, _, rest = text[1:].partition(" ")
    if _is(name, "commands.names.help") or not name:
        return Command(CommandKind.HELP)
    if _is(name, "commands.names.personality"):
        return _personality(rest)
    if _is(name, "commands.names.new"):
        return Command(CommandKind.NEW)
    if _is(name, "commands.names.forget"):
        return Command(CommandKind.FORGET)
    return Command(CommandKind.INVALID, error="commands.unknown", params=(("word", name),))
