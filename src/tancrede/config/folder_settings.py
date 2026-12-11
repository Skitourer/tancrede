"""Allowed and excluded folders written into `config.toml` from the app, pure.

The edit is textual, like a connector activation, so the person's comments and other
keys stay exactly as written.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Sequence

from tancrede.config.template import toml_array

SECTION = re.compile(r"^\s*\[")


def set_folders(text: str, allowed: Sequence[str], excluded: Sequence[str]) -> str:
    """`text` with `allowed_folders` and `excluded_paths` set to these folders."""
    edited = set_root_value(text, "allowed_folders", toml_array(list(allowed)))
    return set_root_value(edited, "excluded_paths", toml_array(list(excluded)))


def set_root_value(text: str, key: str, value: str) -> str:
    """`text` with the top-level `key = value`, replaced or added before any section."""
    lines = text.splitlines()
    root_end = next((i for i, line in enumerate(lines) if SECTION.match(line)), len(lines))
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    start = next((i for i in range(root_end) if pattern.match(lines[i])), None)
    new = f"{key} = {value}".splitlines()
    if start is None:
        insert = root_end
        while insert > 0 and not lines[insert - 1].strip():
            insert -= 1
        lines[insert:insert] = new
    else:
        lines[start : _value_end(lines, start, root_end)] = new
    return "\n".join(lines) + "\n"


def _value_end(lines: list[str], start: int, limit: int) -> int:
    """Index after the last line of the value starting at `start` (arrays span lines)."""
    for end in range(start + 1, limit + 1):
        try:
            tomllib.loads("\n".join(lines[start:end]))
        except tomllib.TOMLDecodeError:
            continue
        return end
    raise ValueError("unreadable value")
