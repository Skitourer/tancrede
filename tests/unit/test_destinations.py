"""Open-mode warnings name each model and its address (SPEC §4)."""

from __future__ import annotations

from tancrede.app.destinations import Destination, destinations_text, model_destinations
from tancrede.config.settings import parse_settings
from tancrede.i18n import t

URL = "https://models.example.test/v1"


def test_each_gateway_gives_its_model_and_address() -> None:
    settings = parse_settings(
        {
            "mode": "open",
            "default_gateway": "remote",
            "gateways": {
                "remote": {"type": "openai", "base_url": URL, "model": "example-model"},
                "bare": {"type": "openai", "base_url": URL},
                "mock": {"type": "mock"},
            },
        }
    )
    assert model_destinations(settings) == (
        Destination("example-model", URL),
        Destination(t("mode.server_model"), URL),
        Destination(t("mode.server_model"), t("mode.mock_address")),
    )


def test_text_lists_every_destination() -> None:
    text = destinations_text([Destination("example-model", URL)])
    assert "example-model" in text and URL in text
    assert destinations_text([]) == t("mode.no_destination")
