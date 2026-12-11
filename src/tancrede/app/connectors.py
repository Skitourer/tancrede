"""Offers for connectors installed after configuration (issue #47).

Detection reads nothing personal (the PATH for `tk`, the registry for classic Outlook)
and activates nothing: only the person's "Activate" edits `config.toml`, and only the
connector's own section, after a backup. Declined offers are kept in the profile folder.
"""

from __future__ import annotations

import json
import logging
import shutil
import tomllib
from collections.abc import Callable
from pathlib import Path

from tancrede.adapters.outlook import outlook_installed
from tancrede.config.connector_offers import (
    Connector,
    Offer,
    activation,
    pending_offers,
    set_section_values,
)
from tancrede.config.profiles import Profile
from tancrede.config.settings import Settings, parse_settings
from tancrede.config.template import outlook_comments
from tancrede.domain.errors import ConfigError
from tancrede.policy.mode_guard import check_settings

log = logging.getLogger(__name__)

DECLINED_FILE = "connector_offers.json"
TameFinder = Callable[[], str | None]
OutlookFinder = Callable[[], bool]


def find_tame() -> str | None:
    """Full path of `tk`, so the desktop app finds it whatever its PATH."""
    return shutil.which("tk")


def detect(
    tame_finder: TameFinder = find_tame, outlook_finder: OutlookFinder = outlook_installed
) -> dict[Connector, str | None]:
    """Installed connectors: a location (may be empty), or None when not installed."""
    return {
        Connector.TAME: tame_finder(),
        Connector.OUTLOOK: "" if outlook_finder() else None,
    }


def activate_in_config(config_file: Path, offer: Offer) -> Path:
    """Turn the connector on in `config_file`; returns the backup. Invalid → nothing written."""
    text = config_file.read_text(encoding="utf-8")
    section, values = activation(offer)
    comments = outlook_comments() if offer.connector is Connector.OUTLOOK else ()
    edited = set_section_values(text, section, values, comments)
    try:
        check_settings(parse_settings(tomllib.loads(edited)))
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        raise ConfigError("connector_activation_invalid", connector=offer.connector.value) from exc
    backup = config_file.with_name(f"{config_file.name}.bak")
    shutil.copy2(config_file, backup)
    config_file.write_text(edited, encoding="utf-8")
    log.info("connector.activated", extra={"code": offer.connector.value})
    return backup


class ConnectorOffers:
    """Offers shown once per start; "Later" simply means "next start"."""

    def __init__(self, config_file: Path, profile_root: Path, offers: tuple[Offer, ...]) -> None:
        self.config_file = config_file
        self._declined_file = profile_root / DECLINED_FILE
        self.pending = offers

    @classmethod
    def at_startup(
        cls,
        settings: Settings,
        profile: Profile,
        config_file: Path,
        profile_root: Path,
        found: dict[Connector, str | None] | None = None,
    ) -> ConnectorOffers:
        if profile is Profile.DEV:  # fixtures only: never look for real tools
            return cls(config_file, profile_root, ())
        declined = read_declined(profile_root / DECLINED_FILE)
        offers = pending_offers(settings, profile, found or detect(), declined)
        return cls(config_file, profile_root, offers)

    def activate(self, offer: Offer) -> Path:
        return activate_in_config(self.config_file, offer)

    def decline(self, offer: Offer) -> None:
        declined = read_declined(self._declined_file) | {offer.connector}
        self._declined_file.parent.mkdir(parents=True, exist_ok=True)
        self._declined_file.write_text(
            json.dumps({"declined": sorted(c.value for c in declined)}), encoding="utf-8"
        )


def read_declined(path: Path) -> frozenset[Connector]:
    """Declined connectors; a missing or damaged file declines nothing."""
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    names = _declined_names(data)
    known = {c.value: c for c in Connector}
    return frozenset(known[name] for name in names if name in known)


def _declined_names(data: object) -> list[str]:
    if not isinstance(data, dict):
        return []
    names: object = data.get("declined")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(names, list):
        return []
    return [str(name) for name in names if isinstance(name, str)]  # pyright: ignore[reportUnknownVariableType]
