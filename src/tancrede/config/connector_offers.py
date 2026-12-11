"""Connectors installed after configuration (issue #47), pure.

Which connectors to offer, and the edit of one `config.toml` section that activates one.
The edit is textual so the person's comments and other sections stay exactly as written.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from tancrede.config.folder_settings import value_end
from tancrede.config.profiles import Profile
from tancrede.config.settings import Settings


class Connector(StrEnum):
    TAME = "tame"
    OUTLOOK = "outlook"


@dataclass(frozen=True)
class Offer:
    connector: Connector
    location: str = ""  # TAME: full path of `tk`


def configured(settings: Settings, connector: Connector) -> bool:
    match connector:
        case Connector.TAME:
            return settings.tasks.store == "tame"
        case Connector.OUTLOOK:
            return settings.outlook.enabled


def pending_offers(
    settings: Settings,
    profile: Profile,
    found: Mapping[Connector, str | None],
    declined: frozenset[Connector],
) -> tuple[Offer, ...]:
    """Installed, not configured, not declined; never in `dev`, which only uses fixtures."""
    if profile is Profile.DEV:
        return ()
    return tuple(
        Offer(connector, location or "")
        for connector, location in found.items()
        if location is not None
        and connector not in declined
        and not configured(settings, connector)
    )


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # a JSON string is a valid TOML basic string


def activation(offer: Offer) -> tuple[str, dict[str, str]]:
    """Section and TOML values that turn the connector on."""
    match offer.connector:
        case Connector.TAME:
            values = {"store": _toml_string("tame")}
            if offer.location:
                values["tame_command"] = _toml_string(offer.location)
            return "tasks", values
        case Connector.OUTLOOK:
            return "outlook", {"enabled": "true"}


HEADER = re.compile(r"^\s*\[\s*([^\[\]]+?)\s*\]\s*(#.*)?$")
ARRAY_HEADER = re.compile(r"^\s*\[\[\s*([^\[\]]+?)\s*\]\]\s*(#.*)?$")


def set_section_values(
    text: str, section: str, values: Mapping[str, str], comments: Sequence[str] = ()
) -> str:
    """`text` with `key = value` set in `[section]` (added if missing, with `comments`
    after its values); a key commented out (`# key = …`) is replaced where it stands;
    nothing else changes."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if _header(line) == section), None)
    if start is None:
        block = [
            "",
            f"[{section}]",
            *(f"{key} = {value}" for key, value in values.items()),
            *comments,
        ]
        while lines and not lines[-1].strip():
            lines.pop()
        return "\n".join(lines + block) + "\n"
    end = next((i for i in range(start + 1, len(lines)) if _header(lines[i])), len(lines))
    missing: list[str] = []
    for key, value in values.items():
        pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
        commented = re.compile(rf"^\s*#\s*{re.escape(key)}\s*=")
        index = next((i for i in range(start + 1, end) if pattern.match(lines[i])), None)
        if index is None:
            index = next((i for i in range(start + 1, end) if commented.match(lines[i])), None)
        if index is None:
            missing.append(f"{key} = {value}")
        elif pattern.match(lines[index]):
            stop = value_end(lines, index, end)  # an array may span several lines
            lines[index:stop] = [f"{key} = {value}"]
            end -= stop - index - 1
        else:
            lines[index] = f"{key} = {value}"
    last = end
    while last > start + 1 and not lines[last - 1].strip():
        last -= 1
    lines[last:last] = missing
    return "\n".join(lines) + "\n"


def _header(line: str) -> str | None:
    """Table name of a `[table]` line; `[[array]]` lines end a table too, so they are
    returned in brackets, never equal to a table name."""
    match = HEADER.match(line)
    if match:
        return match.group(1)
    array = ARRAY_HEADER.match(line)
    return f"[{array.group(1)}]" if array else None
