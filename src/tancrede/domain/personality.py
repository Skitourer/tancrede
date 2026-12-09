"""Personality profile: 14 bounded dimensions (SPEC §15), pure.

Values are closed sets (or 0…5 for humour); anything else is refused. The profile
only changes how the assistant talks, never what it is allowed to do.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from enum import StrEnum
from typing import Any

from tancrede.domain.errors import InvalidInput


class Dimension(StrEnum):
    FORMALITY = "formality"
    WARMTH = "warmth"
    CONCISION = "concision"
    FRANKNESS = "frankness"
    HUMOUR = "humour"
    HUMOUR_STYLE = "humour_style"
    HUMOUR_CONTEXT = "humour_context"
    INITIATIVE = "initiative"
    TECHNICAL_DEPTH = "technical_depth"
    STRUCTURE = "structure"
    TEACHING = "teaching"
    REGISTER = "register"
    ADDRESS = "address"
    FOLLOW_UPS = "follow_ups"


LEVELS: dict[Dimension, tuple[str, ...]] = {
    Dimension.FORMALITY: ("familiar", "natural", "formal"),
    Dimension.WARMTH: ("reserved", "cordial", "warm"),
    Dimension.CONCISION: ("brief", "balanced", "detailed"),
    Dimension.FRANKNESS: ("diplomatic", "direct", "very_direct"),
    Dimension.HUMOUR_STYLE: ("gentle", "dry", "wordplay"),
    Dimension.HUMOUR_CONTEXT: ("light_moments", "anywhere"),
    Dimension.INITIATIVE: ("on_request", "suggestions", "proactive"),
    Dimension.TECHNICAL_DEPTH: ("summary", "adapted", "expert"),
    Dimension.STRUCTURE: ("narrative", "light", "structured"),
    Dimension.TEACHING: ("minimal", "when_needed", "explanatory"),
    Dimension.REGISTER: ("everyday", "professional", "specialised"),
    Dimension.ADDRESS: ("tu", "vous", "context"),
    Dimension.FOLLOW_UPS: ("on_request", "discreet", "proactive"),
}
HUMOUR_MAX = 5
# Humour sub-settings only matter when humour is above 0 (T-PERSO-04).
HUMOUR_SETTINGS = (Dimension.HUMOUR_STYLE, Dimension.HUMOUR_CONTEXT)


@dataclass(frozen=True)
class PersonalityProfile:
    """Defaults = values validated by the user on 2026-12-09 (SPEC §15)."""

    enabled: bool = True
    formality: str = "natural"
    warmth: str = "cordial"
    concision: str = "balanced"
    frankness: str = "direct"
    humour: int = 1
    humour_style: str = "gentle"
    humour_context: str = "light_moments"
    initiative: str = "suggestions"
    technical_depth: str = "adapted"
    structure: str = "light"
    teaching: str = "when_needed"
    register: str = "professional"
    address: str = "tu"
    follow_ups: str = "discreet"

    def value(self, dimension: Dimension) -> str | int:
        return getattr(self, dimension.value)

    def with_value(self, dimension: Dimension, value: str | int) -> PersonalityProfile:
        return replace(self, **{dimension.value: check_value(dimension, value)})

    def to_json(self) -> str:
        return json.dumps({f.name: getattr(self, f.name) for f in fields(self)}, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> PersonalityProfile:
        """Stored profile; unknown keys ignored, invalid values back to the default."""
        try:
            loaded: object = json.loads(text)
        except ValueError:
            loaded = {}
        data: dict[str, Any] = (
            {str(k): v for k, v in loaded.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            if isinstance(loaded, dict)
            else {}
        )
        profile = cls(enabled=bool(data.get("enabled", True)))
        for dimension in Dimension:
            if dimension.value in data:
                try:
                    profile = profile.with_value(dimension, data[dimension.value])
                except InvalidInput:
                    continue
        return profile


NEUTRAL = PersonalityProfile(humour=0, address="vous")
DEFAULT = PersonalityProfile()
PRESETS: dict[str, PersonalityProfile] = {
    "discreet": PersonalityProfile(
        warmth="reserved",
        concision="brief",
        humour=0,
        initiative="on_request",
        teaching="minimal",
        follow_ups="on_request",
    ),
    "balanced": DEFAULT,
    "coach": PersonalityProfile(
        warmth="warm",
        humour=1,
        initiative="proactive",
        structure="structured",
        teaching="explanatory",
        follow_ups="proactive",
    ),  # fmt: skip
    "companion": PersonalityProfile(
        formality="familiar",
        warmth="warm",
        humour=3,
        initiative="proactive",
        register="everyday",
    ),  # fmt: skip
}


def check_value(dimension: Dimension, value: object) -> str | int:
    if dimension is Dimension.HUMOUR:
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= HUMOUR_MAX:
            raise InvalidInput("personality_value", dimension=dimension.value, value=value)
        return value
    if value not in LEVELS[dimension]:
        raise InvalidInput("personality_value", dimension=dimension.value, value=value)
    return str(value)
