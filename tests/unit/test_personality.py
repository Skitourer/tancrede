"""Personality profile, its prompt and the chat commands (SPEC §15, T-PERSO-01/02)."""

from __future__ import annotations

import pytest

from tancrede.domain.errors import InvalidInput
from tancrede.domain.personality import (
    DEFAULT,
    LEVELS,
    NEUTRAL,
    PRESETS,
    Dimension,
    PersonalityProfile,
    check_value,
)
from tancrede.i18n import has_key, t
from tancrede.services.chat_commands import CommandKind, parse_command
from tancrede.services.personality_prompt import GUARDRAILS, personality_instructions


def _all_values(dimension: Dimension) -> list[str | int]:
    if dimension is Dimension.HUMOUR:
        return list(range(6))
    return list(LEVELS[dimension])


@pytest.mark.parametrize("dimension", list(Dimension))
def test_t_perso_01_every_value_gives_a_fixed_sentence(dimension: Dimension) -> None:
    sentences: set[str] = set()
    for value in _all_values(dimension):
        prompt = personality_instructions(DEFAULT.with_value(dimension, value))
        assert prompt.startswith(GUARDRAILS)
        assert prompt == personality_instructions(DEFAULT.with_value(dimension, value))
        sentences.add(prompt)
    assert len(sentences) == len(_all_values(dimension))  # each value changes the prompt


def test_t_perso_01_guardrails_stay_when_the_style_is_off() -> None:
    off = PersonalityProfile(enabled=False, humour=5)
    assert personality_instructions(off) == GUARDRAILS


def test_values_are_closed_sets() -> None:
    assert check_value(Dimension.HUMOUR, 3) == 3
    assert check_value(Dimension.ADDRESS, "vous") == "vous"
    for dimension, value in [
        (Dimension.HUMOUR, 6),
        (Dimension.HUMOUR, True),
        (Dimension.HUMOUR, "2"),
        (Dimension.ADDRESS, "toi"),
    ]:
        with pytest.raises(InvalidInput):
            check_value(dimension, value)


def test_json_round_trip_and_invalid_values_fall_back() -> None:
    profile = PRESETS["coach"]
    assert PersonalityProfile.from_json(profile.to_json()) == profile
    damaged = PersonalityProfile.from_json('{"humour": 42, "address": "toi", "warmth": "warm"}')
    assert (damaged.humour, damaged.address, damaged.warmth) == (1, "tu", "warm")
    assert PersonalityProfile.from_json("not json") == DEFAULT


def test_neutral_profile_has_no_humour_and_uses_vous() -> None:
    assert (NEUTRAL.humour, NEUTRAL.address) == (0, "vous")


def test_every_level_and_preset_has_a_label() -> None:
    for dimension in Dimension:
        assert has_key(f"personality.dimension.{dimension.value}")
        assert has_key(f"personality.aliases.{dimension.value}")
        for level in LEVELS.get(dimension, ()):
            assert has_key(f"personality.level.{dimension.value}.{level}")
    for name in PRESETS:
        assert has_key(f"personality.preset.{name}")


@pytest.mark.parametrize(
    ("text", "kind", "dimension", "value"),
    [
        ("/perso", CommandKind.SHOW, None, None),
        ("/perso humour 2", CommandKind.SET, Dimension.HUMOUR, 2),
        ("/perso tutoiement vous", CommandKind.SET, Dimension.ADDRESS, "vous"),
        ("/perso concision bref", CommandKind.SET, Dimension.CONCISION, "brief"),
        ("/perso franchise très direct", CommandKind.SET, Dimension.FRANKNESS, "very_direct"),
        ("/perso formalité soutenu", CommandKind.SET, Dimension.FORMALITY, "formal"),
        ("/perso neutre", CommandKind.NEUTRAL, None, None),
        ("/perso défaut", CommandKind.DEFAULT, None, None),
        ("/perso off", CommandKind.OFF, None, None),
        ("/perso on", CommandKind.ON, None, None),
        ("/perso annuler", CommandKind.UNDO, None, None),
        ("/perso historique", CommandKind.HISTORY, None, None),
        ("/aide", CommandKind.HELP, None, None),
        ("/nouvelle", CommandKind.NEW, None, None),
        ("/oublier", CommandKind.FORGET, None, None),
    ],
)
def test_t_perso_02_commands_are_parsed(
    text: str, kind: CommandKind, dimension: Dimension | None, value: object
) -> None:
    command = parse_command(text)
    assert command is not None
    assert (command.kind, command.dimension, command.value) == (kind, dimension, value)


def test_presets_by_name() -> None:
    for text, name in [("/perso profil coach", "coach"), ("/perso complice", "companion")]:
        command = parse_command(text)
        assert command is not None and (command.kind, command.preset) == (CommandKind.PRESET, name)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("/perso humour 9", "commands.bad_value"),
        ("/perso tutoiement toi", "commands.bad_value"),
        ("/perso couleur rouge", "commands.bad_dimension"),
        ("/perso profil inconnu", "commands.bad_preset"),
        ("/xyz", "commands.unknown"),
    ],
)
def test_t_perso_02_invalid_commands_list_what_is_allowed(text: str, error: str) -> None:
    command = parse_command(text)
    assert command is not None and command.kind is CommandKind.INVALID
    assert command.error == error
    assert "{" not in t(error).format(**dict(command.params))  # every placeholder filled


def test_ordinary_text_is_not_a_command() -> None:
    assert parse_command("Bonjour") is None
    assert parse_command("Le chemin /tmp/x est plein") is None
