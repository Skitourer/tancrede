"""Mode switches (SPEC §4, T-MODE-05, T-MODE-06). Deterministic.

The configured mode only takes effect once confirmed: the first launch in
`open` and every switch from `enclave` to `open` need a blocking confirmation.
Going back to `enclave` is always allowed (it only adds guardrails).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from tancrede.domain.errors import ModeViolation
from tancrede.domain.modes import Mode


class ModePrompt(StrEnum):
    FIRST_LAUNCH_OPEN = "first_launch_open"
    SWITCH_TO_OPEN = "switch_to_open"


ConfirmMode = Callable[[ModePrompt], bool]


def refuse(prompt: ModePrompt) -> bool:
    """Default answer when nobody can confirm (non-interactive use)."""
    return False


@dataclass(frozen=True)
class ModeResolution:
    effective: Mode
    change: tuple[Mode | None, Mode] | None  # to record as `ModeChange`


def resolve_mode(configured: Mode, recorded: Mode | None, confirm: ConfirmMode) -> ModeResolution:
    if configured == recorded:
        return ModeResolution(configured, None)
    if configured == "enclave":
        return ModeResolution("enclave", (recorded, "enclave"))
    if recorded is None:
        if not confirm(ModePrompt.FIRST_LAUNCH_OPEN):
            raise ModeViolation("open mode was not acknowledged at first launch")
        return ModeResolution("open", (None, "open"))
    if confirm(ModePrompt.SWITCH_TO_OPEN):
        return ModeResolution("open", ("enclave", "open"))
    return ModeResolution("enclave", None)  # stays enclave (T-MODE-06)
