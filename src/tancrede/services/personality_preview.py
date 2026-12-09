"""Sample answer for a personality profile, built without model (SPEC §15, T-PERSO-04).

Every dimension changes the sample in a visible way, so the settings screen can show
the effect of a value before it is saved. The texts are fixed translations about a
fictitious project; the sample is only an illustration, never sent to a model.
"""

from __future__ import annotations

from tancrede.domain.personality import NEUTRAL, PersonalityProfile
from tancrede.i18n import t

KEY = "personality.preview"


def _line(name: str, **values: str) -> str:
    return t(f"{KEY}.{name}", **values)


def _facts(profile: PersonalityProfile) -> list[str]:
    review = _line(
        "fact_review",
        review=_line(f"review_{profile.register}"),
        detail=_line(f"detail_{profile.technical_depth}"),
    )
    facts = [review, _line("fact_late"), _line("fact_supplier")]
    count = {"brief": 1, "balanced": 2, "detailed": 3}[profile.concision]
    return facts[:count]


def _body(profile: PersonalityProfile) -> list[str]:
    facts = _facts(profile)
    match profile.structure:
        case "narrative":
            return [" ".join(facts)]
        case "structured":
            return ["\n".join(f"- {fact}" for fact in facts)]
        case _:
            return facts


def _humour(profile: PersonalityProfile) -> list[str]:
    if profile.humour == 0:
        return []
    # One translated ending per level (1…5), so the preview reacts to every step.
    if profile.humour_context == "light_moments":
        return [_line("humour_kept")]
    return [_line(f"humour_{profile.humour_style}") + _line(f"humour_end_{profile.humour}")]


def _optional(name: str, value: str) -> list[str]:
    """One line per value; an empty translation means nothing is said."""
    text = _line(f"{name}_{value}")
    return [text] if text else []


def sample_answer(profile: PersonalityProfile) -> str:
    """Markdown answer to the sample question, as this profile would shape it."""
    if not profile.enabled:
        profile = NEUTRAL
    address = "tu" if profile.address == "tu" else "vous"
    parts = [_line(f"greeting_{profile.formality}_{address}")]
    parts += _body(profile)
    parts += _optional("teaching", profile.teaching)
    parts += _optional("frankness", profile.frankness)
    parts += _humour(profile)
    parts += _optional(f"initiative_{address}", profile.initiative)
    parts += _optional("follow_ups", profile.follow_ups)
    parts += _optional("warmth", profile.warmth)
    return "\n\n".join(parts)


def sample_question() -> str:
    return _line("question")
