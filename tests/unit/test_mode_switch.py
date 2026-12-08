from __future__ import annotations

import pytest

from tancrede.domain.errors import ModeViolation
from tancrede.policy.mode_switch import ModePrompt, ModeResolution, refuse, resolve_mode


def _accept(prompt: ModePrompt) -> bool:
    return True


def test_first_launch_enclave_is_recorded_without_question() -> None:
    assert resolve_mode("enclave", None, refuse) == ModeResolution("enclave", (None, "enclave"))


def test_t_mode_05_first_launch_open_needs_acknowledgement() -> None:
    asked: list[ModePrompt] = []

    def answer(prompt: ModePrompt) -> bool:
        asked.append(prompt)
        return False

    with pytest.raises(ModeViolation):
        resolve_mode("open", None, answer)
    assert asked == [ModePrompt.FIRST_LAUNCH_OPEN]
    assert resolve_mode("open", None, _accept) == ModeResolution("open", (None, "open"))


def test_t_mode_06_switch_to_open_needs_confirmation() -> None:
    assert resolve_mode("open", "enclave", refuse) == ModeResolution("enclave", None)
    assert resolve_mode("open", "enclave", _accept) == ModeResolution("open", ("enclave", "open"))


def test_back_to_enclave_and_no_change() -> None:
    assert resolve_mode("enclave", "open", refuse) == ModeResolution("enclave", ("open", "enclave"))
    assert resolve_mode("open", "open", refuse) == ModeResolution("open", None)
