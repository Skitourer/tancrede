"""UI strings (French, SPEC §7)."""

from __future__ import annotations

import tomllib
from functools import cache
from importlib.resources import files
from typing import cast


@cache
def _strings(locale: str) -> dict[str, str]:
    data = tomllib.loads(files("tancrede").joinpath(f"locales/{locale}.toml").read_text("utf-8"))
    flat: dict[str, str] = {}

    def walk(prefix: str, node: dict[str, object]) -> None:
        for key, value in node.items():
            full = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                walk(full, cast(dict[str, object], value))
            else:
                flat[full] = str(value)

    walk("", data)
    return flat


def has_key(key: str, locale: str = "fr") -> bool:
    return key in _strings(locale)


def t(key: str, locale: str = "fr", **kwargs: object) -> str:
    template = _strings(locale).get(key, key)
    return template.format(**kwargs) if kwargs else template


def argparse_gettext(message: str) -> str:
    key = f"argparse.{message}"
    return t(key) if has_key(key) else message


def translate_argparse() -> None:
    """Route argparse's own messages (usage, errors) through the locale file.

    argparse looks its messages up with `gettext` through its module-level `_`;
    replacing that function is the gettext hook without a compiled catalogue.
    """
    import argparse

    setattr(argparse, "_", argparse_gettext)  # noqa: B010
