"""UI strings: French and English locale files, one current language (SPEC §7)."""

from __future__ import annotations

import locale
import os
import tomllib
from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import cast

LOCALES = ("fr", "en")
DEFAULT_LOCALE = "fr"
_current = DEFAULT_LOCALE


def set_locale(code: str) -> None:
    """Language of every later `t()` call; unknown codes are refused."""
    global _current
    if code not in LOCALES:
        raise ValueError(f"unknown locale: {code}")
    _current = code


def current_locale() -> str:
    return _current


def system_locale(environ: Mapping[str, str] = os.environ) -> str:
    """The system language name, e.g. "fr_FR" (Linux) or "French_France" (Windows)."""
    for variable in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if environ.get(variable):
            return environ[variable]
    return locale.getlocale()[0] or ""


def choose_locale(setting: str, system: str) -> str:
    """`fr` or `en` as set; `auto`: French for a French system, English otherwise."""
    if setting in LOCALES:
        return setting
    return "fr" if system.lower().startswith(("fr", "french")) else "en"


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


def has_key(key: str, locale: str | None = None) -> bool:
    return key in _strings(locale or _current)


def t(key: str, locale: str | None = None, **kwargs: object) -> str:
    template = _strings(locale or _current).get(key, key)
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
