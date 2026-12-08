"""Installation modes (SPEC §4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Mode = Literal["enclave", "open"]


@dataclass(frozen=True)
class ModeChange:
    id: int
    from_mode: Mode | None  # None on first launch
    to_mode: Mode
    confirmed_at: str
