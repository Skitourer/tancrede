"""User-facing error messages come from the translation resources (AGENTS §1)."""

from __future__ import annotations

import ast
import string
from pathlib import Path

import pytest

from tancrede.config.settings import load_settings
from tancrede.domain import errors
from tancrede.domain.errors import ConfigError, InvalidInput, ModelUnavailable, TancredeError
from tancrede.i18n import has_key, t

SRC = Path(__file__).resolve().parents[2] / "src" / "tancrede"
ERROR_NAMES = {
    name
    for name, value in vars(errors).items()
    if isinstance(value, type) and issubclass(value, TancredeError)
}


def _raised_errors() -> list[tuple[str, ast.Call]]:
    found: list[tuple[str, ast.Call]] = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ERROR_NAMES
            ):
                found.append((str(path.relative_to(SRC)), node))
    return found


def test_every_raised_error_has_a_translated_message() -> None:
    problems: list[str] = []
    calls = _raised_errors()
    assert calls
    for where, call in calls:
        first = call.args[0] if call.args else None
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            problems.append(f"{where}:{call.lineno}: message code must be a literal")
            continue
        key = f"errors.{first.value}"
        if not has_key(key):
            problems.append(f"{where}:{call.lineno}: no translation for {key}")
            continue
        fields = {name for _, name, _, _ in string.Formatter().parse(t(key)) if name}
        given = {kw.arg for kw in call.keywords if kw.arg}
        if fields != given:
            problems.append(f"{where}:{call.lineno}: {key} expects {fields}, got {given}")
    assert problems == []


def test_message_is_translated() -> None:
    assert str(ConfigError("unknown_gateway", name="local")) == "passerelle inconnue : « local »."


def test_untranslated_code_is_shown_as_is() -> None:
    # Third-party gateway plugins may raise free text.
    assert str(ModelUnavailable("plugin quota reached")) == "plugin quota reached"


def test_invalid_input_is_a_value_error() -> None:
    assert issubclass(InvalidInput, ValueError)


def test_missing_configuration_points_to_the_template(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        load_settings(tmp_path / "config.toml")
    assert "config.example.toml" in str(info.value)
