"""Chat commands `/…` (SPEC §14): handled by code, without model.

Words are matched against the labels of the locale file, case and accents ignored,
so `/perso humour 2`, `/perso tutoiement vous` or `/perso concision bref` work.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from tancrede.domain.personality import HUMOUR_MAX, LEVELS, PRESETS, Dimension
from tancrede.domain.rituals import Energy, RitualKind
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
    CLEAR = "clear"
    QUIT = "quit"  # close the window (W4-37)
    FORGET = "forget"
    RITUAL = "ritual"  # morning plan, evening review, weekly review
    ENERGY = "energy"  # energy check-in (T-ENERGY-01)
    MEMORY = "memory"  # list what Tancrède remembers (T-MEM-01)
    MEMORY_FORGET = "memory_forget"  # forget one fact, by number
    TAME = "tame"  # `/tk …`: the person's own tk command, run as typed (`value` = the rest)
    STYLE = "style"  # consent to style learning: `value` True/False, None to show (T-STYLE-01)
    INVALID = "invalid"  # message key in `error`, details in `params`


@dataclass(frozen=True)
class Command:
    kind: CommandKind
    dimension: Dimension | None = None
    value: str | int | None = None
    preset: str | None = None
    ritual: RitualKind | None = None
    energy: Energy | None = None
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
    if _is(name, "commands.names.tame"):
        return Command(CommandKind.TAME, value=rest.strip())
    if _is(name, "commands.names.new"):
        return Command(CommandKind.NEW)
    if _is(name, "commands.names.clear"):
        return Command(CommandKind.CLEAR)
    if _is(name, "commands.names.quit"):
        return Command(CommandKind.QUIT)
    if _is(name, "commands.names.forget"):
        return Command(CommandKind.FORGET)
    if _is(name, "commands.names.memory"):
        words = rest.split()
        if not words:
            return Command(CommandKind.MEMORY)
        if len(words) == 2 and _is(words[0], "commands.names.forget") and words[1].isdigit():
            return Command(CommandKind.MEMORY_FORGET, value=int(words[1]))
        return Command(CommandKind.INVALID, error="commands.bad_memory")
    if _is(name, "commands.names.style"):
        word = rest.strip()
        if not word:
            return Command(CommandKind.STYLE)
        for key, granted in (("personality.words.on", True), ("personality.words.off", False)):
            if _is(word, key):
                return Command(CommandKind.STYLE, value=granted)
        return Command(CommandKind.INVALID, error="commands.bad_style")
    if _is(name, "commands.names.energy"):
        for level in Energy:
            if rest.strip() and _is(rest.strip(), f"commands.energy.{level.value}"):
                return Command(CommandKind.ENERGY, energy=level)
        return Command(CommandKind.INVALID, error="commands.bad_energy")
    for kind in RitualKind:
        if _is(name, f"commands.names.{kind.value}"):
            return Command(CommandKind.RITUAL, ritual=kind)
    return Command(CommandKind.INVALID, error="commands.unknown", params=(("word", name),))


@dataclass(frozen=True)
class Suggestion:
    """One completion of the command being typed; `usage` ends with a space when it
    still needs a value."""

    usage: str
    description: str
    parent: str = "/"  # shown only once the typed text starts with it

    @property
    def complete(self) -> bool:
        return not self.usage.endswith(" ")


SIMPLE_COMMANDS = (
    ("help", ""),
    ("clear", ""),
    ("quit", ""),
    ("new", ""),
    ("forget", ""),
    ("memory", ""),
    ("style", ""),
    ("morning", ""),
    ("evening", ""),
    ("weekly", ""),
    ("personality", ""),
    ("personality", "preset"),
    ("personality", "neutral"),
    ("personality", "default"),
    ("personality", "off"),
    ("personality", "on"),
    ("personality", "undo"),
    ("personality", "history"),
)


def _name(key: str) -> str:
    """First word of a locale word list: the one shown to the person."""
    return t(key).split()[0]


def _dimension_word(dimension: Dimension) -> str:
    label = t(f"personality.dimension.{dimension.value}").lower()
    return label if " " not in label else _name(f"personality.aliases.{dimension.value}")


def _values(dimension: Dimension) -> list[str]:
    if dimension is Dimension.HUMOUR:
        return [str(level) for level in range(HUMOUR_MAX + 1)]
    return [t(f"personality.level.{dimension.value}.{level}") for level in LEVELS[dimension]]


def command_catalogue() -> tuple[Suggestion, ...]:
    """Every direct command (no model), with the values each one accepts."""
    perso = f"/{_name('commands.names.personality')} "
    entries: list[Suggestion] = []
    for command, word in SIMPLE_COMMANDS:
        key = f"commands.suggest.{command}{'_' + word if word else ''}"
        usage = f"/{_name(f'commands.names.{command}')}"
        if word:
            usage = f"{perso}{_name(f'personality.words.{word}')}"
        entries.append(Suggestion(usage + (" " if word == "preset" else ""), t(key)))
    entries.append(Suggestion(f"/{_name('commands.names.tame')} ", t("commands.suggest.tame")))
    energy = f"/{_name('commands.names.energy')} "
    for level in Energy:
        usage = energy + _name(f"commands.energy.{level.value}")
        entries.append(Suggestion(usage, t(f"commands.suggest.energy_{level.value}")))
    preset = f"{perso}{_name('personality.words.preset')} "
    for name in PRESETS:
        label = t(f"personality.preset.{name}")
        entries.append(Suggestion(preset + label, t("commands.suggest.apply_preset"), preset))
    for dimension in Dimension:
        prefix = f"{perso}{_dimension_word(dimension)} "
        label = t(f"personality.dimension.{dimension.value}")
        describe = t("commands.suggest.set_dimension", dimension=label)
        entries.append(Suggestion(prefix, describe, perso))
        for value in _values(dimension):
            entries.append(Suggestion(prefix + value, describe, prefix))
    return tuple(entries)


def suggest(text: str) -> list[Suggestion]:
    """Commands matching what is typed so far (case and accents ignored)."""
    if not text.startswith("/") or "\n" in text:
        return []
    typed = normalize(text)
    return [
        entry
        for entry in command_catalogue()
        if typed.startswith(normalize(entry.parent))
        and normalize(entry.usage).startswith(typed)
        and not (normalize(entry.usage) == typed and not entry.complete)  # already typed
    ]
