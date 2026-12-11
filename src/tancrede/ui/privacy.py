"""Help › Privacy: how Tancrède handles confidentiality, then this installation's settings."""

from __future__ import annotations

from collections.abc import Sequence

from tancrede.app.destinations import Destination, destinations_text
from tancrede.i18n import t

PRIVACY_GUIDE_PAGE = "guide/privacy/"


def privacy_lines(
    *,
    mode: str,
    overridden: bool,
    destinations: Sequence[Destination],
    excluded_labels: int,
    outlook: bool,
    skip_private: bool,
) -> list[str]:
    """The fixed explanation (translation resources) followed by the current settings."""
    if mode == "open":
        mode_text = t("ui.privacy.mode_open")
    else:
        mode_text = t("ui.privacy.mode_overridden" if overridden else "ui.privacy.mode_enclave")
    if not outlook:
        outlook_text = t("ui.privacy.outlook_off")
    else:
        key = (
            "ui.privacy.outlook_private_reduced"
            if skip_private
            else "ui.privacy.outlook_private_read"
        )
        outlook_text = t(key)
    models = ["    " + line for line in destinations_text(destinations).splitlines()]
    return [
        *t("ui.privacy.text").splitlines(),
        "",
        t("ui.privacy.current"),
        "  • " + mode_text,
        "  • " + t("ui.privacy.models"),
        *models,
        "  • " + t("ui.privacy.labels", count=excluded_labels),
        "  • " + t("ui.privacy.pseudonyms"),
        "  • " + outlook_text,
    ]
