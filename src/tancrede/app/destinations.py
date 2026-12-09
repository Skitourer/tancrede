"""Where data may go in open mode: each configured model and its address (SPEC §4).

Shown in the open-mode warnings and the mode indicator so the person knows exactly
which model, on which server, receives their questions and excerpts.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from tancrede.config.settings import Settings
from tancrede.i18n import t
from tancrede.policy.mode_switch import ModePrompt

MOCK_TYPE = "mock"


@dataclass(frozen=True)
class Destination:
    model: str
    address: str


# Answers a blocking open-mode question, shown with the destinations text (T-MODE-05/06).
ConfirmOpen = Callable[[ModePrompt, str], bool]


def refuse_open(prompt: ModePrompt, destinations: str) -> bool:
    """Default answer when nobody can confirm (non-interactive use)."""
    return False


def destination(base_url: str | None, model: str | None, gateway_type: str) -> Destination:
    if gateway_type == MOCK_TYPE:
        return Destination(model or MOCK_TYPE, t("mode.mock_address"))
    address = base_url or t("mode.plugin_address", type=gateway_type)
    return Destination(model or t("mode.server_model"), address)


def model_destinations(settings: Settings) -> tuple[Destination, ...]:
    """Every configured gateway: any of them may receive data once open mode is on."""
    return tuple(
        destination(gateway.base_url, gateway.model, gateway.type)
        for gateway in settings.gateways.values()
    )


def destinations_text(destinations: Sequence[Destination]) -> str:
    if not destinations:
        return t("mode.no_destination")
    return "\n".join(t("mode.destination", model=d.model, address=d.address) for d in destinations)
