"""T-PERSO-04: the preview shows every dimension without model."""

from __future__ import annotations

import pytest

from tancrede.domain.personality import (
    DEFAULT,
    HUMOUR_SETTINGS,
    LEVELS,
    NEUTRAL,
    PRESETS,
    Dimension,
    PersonalityProfile,
)
from tancrede.services.personality_preview import sample_answer, sample_question
from tancrede.services.personality_prompt import personality_instructions

HUMOROUS = DEFAULT.with_value(Dimension.HUMOUR, 2).with_value(Dimension.HUMOUR_CONTEXT, "anywhere")


@pytest.mark.parametrize("dimension", [d for d in Dimension if d is not Dimension.ADDRESS])
def test_t_perso_04_every_value_changes_the_preview(dimension: Dimension) -> None:
    values: list[str | int] = (
        list(range(6)) if dimension is Dimension.HUMOUR else list(LEVELS[dimension])
    )
    previews = {sample_answer(HUMOROUS.with_value(dimension, value)) for value in values}
    assert len(previews) == len(values)


def test_t_perso_04_address_changes_the_preview() -> None:
    tu = sample_answer(DEFAULT.with_value(Dimension.ADDRESS, "tu"))
    vous = sample_answer(DEFAULT.with_value(Dimension.ADDRESS, "vous"))
    assert tu != vous and "tu" in tu.split()


def test_preview_is_neutral_when_the_personality_is_off() -> None:
    off = PersonalityProfile(enabled=False, humour=5, formality="familiar")
    assert sample_answer(off) == sample_answer(NEUTRAL)
    assert sample_question()


def test_humour_kept_for_light_moments_is_said_not_shown() -> None:
    light = DEFAULT.with_value(Dimension.HUMOUR, 3)
    assert sample_answer(light) != sample_answer(HUMOROUS)
    assert sample_answer(light.with_value(Dimension.HUMOUR_STYLE, "dry")) == sample_answer(light)


def test_humour_settings_leave_the_prompt_when_humour_is_off() -> None:
    no_humour = DEFAULT.with_value(Dimension.HUMOUR, 0)
    for dimension in HUMOUR_SETTINGS:
        for value in LEVELS[dimension]:
            changed = no_humour.with_value(dimension, value)
            assert personality_instructions(changed) == personality_instructions(no_humour)


def test_presets_keep_valid_humour_settings() -> None:
    for preset in PRESETS.values():
        for dimension in HUMOUR_SETTINGS:
            assert preset.value(dimension) in LEVELS[dimension]
