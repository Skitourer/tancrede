"""Outlook actions and the person's mail domains changed from the app (Settings › Outlook)."""

from __future__ import annotations

import logging
import re
import shutil
import tomllib
from collections.abc import Sequence
from pathlib import Path

from tancrede.config.connector_offers import set_section_values
from tancrede.config.settings import Settings, parse_settings
from tancrede.config.template import inline_array
from tancrede.domain.errors import ConfigError, InvalidInput
from tancrede.policy.mode_guard import check_settings

log = logging.getLogger(__name__)

# Order shown in the dialog: reversible actions first, then the strong confirmation ones.
REVERSIBLE_ACTIONS = ("read_state", "move", "draft", "appointment")
STRONG_ACTIONS = ("send", "delete", "invite", "respond", "delete_event")
DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")


def parse_domains(text: str) -> list[str]:
    """`"@orion.example, helios.example"` → `["orion.example", "helios.example"]`."""
    domains: list[str] = []
    for part in re.split(r"[\s,;]+", text):
        domain = part.strip().lstrip("@").casefold()
        if not domain:
            continue
        if not DOMAIN.fullmatch(domain):
            raise InvalidInput("outlook_domain", domain=part.strip())
        if domain not in domains:
            domains.append(domain)
    return domains


def save_outlook(config_file: Path, actions: Sequence[str], domains: Sequence[str]) -> Settings:
    """Write `actions` and `internal_domains` into `[outlook]`, keeping a `.bak` copy;
    comments and other keys stay as written; invalid → nothing written."""
    text = config_file.read_text(encoding="utf-8")
    ordered = [a for a in (*REVERSIBLE_ACTIONS, *STRONG_ACTIONS) if a in actions]
    values = {"actions": inline_array(ordered), "internal_domains": inline_array(list(domains))}
    edited = set_section_values(text, "outlook", values)
    try:
        settings = parse_settings(tomllib.loads(edited))
        check_settings(settings)
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        raise ConfigError("outlook_settings_invalid") from exc
    shutil.copy2(config_file, config_file.with_name(f"{config_file.name}.bak"))
    config_file.write_text(edited, encoding="utf-8")
    log.info("outlook.settings_saved", extra={"count": len(ordered)})
    return settings
