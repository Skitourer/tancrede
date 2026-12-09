"""Interface languages (SPEC §7): French and English files in step, language choice."""

from __future__ import annotations

import re
import tomllib
from importlib.resources import files

import pytest

from tancrede import i18n
from tancrede.i18n import LOCALES, choose_locale, set_locale, system_locale, t
from tancrede.services.chat_commands import CommandKind, parse_command, suggest

PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _flat(locale: str) -> dict[str, str]:
    text = files("tancrede").joinpath(f"locales/{locale}.toml").read_text("utf-8")
    flat: dict[str, str] = {}

    def walk(prefix: str, node: dict[str, object]) -> None:
        for key, value in node.items():
            full = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                walk(full, value)  # pyright: ignore[reportUnknownArgumentType]
            else:
                flat[full] = str(value)

    walk("", tomllib.loads(text))
    return flat


def test_every_locale_has_the_same_keys_and_placeholders() -> None:
    french = _flat("fr")
    for locale in LOCALES:
        other = _flat(locale)
        assert sorted(other) == sorted(french), locale
        for key, text in french.items():
            assert set(PLACEHOLDER.findall(other[key])) == set(PLACEHOLDER.findall(text)), key


@pytest.mark.parametrize(
    ("setting", "system", "expected"),
    [
        ("auto", "fr_FR.UTF-8", "fr"),
        ("auto", "French_France", "fr"),  # Windows locale names
        ("auto", "en_GB", "en"),
        ("auto", "C.UTF-8", "en"),
        ("auto", "", "en"),
        ("fr", "en_US", "fr"),
        ("en", "fr_FR", "en"),
    ],
)
def test_choose_locale(setting: str, system: str, expected: str) -> None:
    assert choose_locale(setting, system) == expected


def test_system_locale_reads_the_environment_first() -> None:
    # Imported at collection time: the real function, not the French stub of conftest.
    assert system_locale({"LANG": "fr_FR.UTF-8"}) == "fr_FR.UTF-8"
    assert system_locale({"LC_ALL": "en_US.UTF-8", "LANG": "fr_FR.UTF-8"}) == "en_US.UTF-8"
    assert i18n.system_locale({}) == "fr_FR"  # the stub


def test_english_texts_and_commands() -> None:
    set_locale("en")
    assert t("ui.menu.views") == "View"
    assert t("ui.brief.title", day="2027-03-10") == "Daily overview — 2027-03-10"
    command = parse_command("/style humour 2")
    assert command is not None and (command.kind, command.value) == (CommandKind.SET, 2)
    assert parse_command("/perso concision brief") is not None  # French names still work
    usages = [entry.usage for entry in suggest("/")]
    assert {"/help", "/clear", "/new", "/forget", "/style"} <= set(usages)
    clear = parse_command("/effacer")
    assert clear is not None and clear.kind is CommandKind.CLEAR


def test_unknown_locale_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown locale"):
        set_locale("de")
