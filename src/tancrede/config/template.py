"""Renders the `config.toml` written by `tancrede config init` (pure, no I/O)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from tancrede.domain.modes import Mode
from tancrede.i18n import t

GATEWAY_NAME = "local"
DEFAULT_BASE_URL = "http://localhost:11434/v1"  # Ollama's OpenAI-compatible endpoint


@dataclass(frozen=True)
class ConfigAnswers:
    mode: Mode
    base_url: str
    model: str
    allowed_folders: list[Path] = field(default_factory=list[Path])
    excluded_labels: list[str] = field(default_factory=list[str])
    allowed_hosts: list[str] = field(default_factory=list[str])
    api_key: str | None = None
    tame_command: str | None = None  # tasks kept in TAME through this command (SPEC §16)
    outlook: bool = False  # Outlook connector on (SPEC §17); asked only when Outlook is found


def _string(value: str) -> str:
    # JSON string escapes (\" \\ \n \uXXXX) are valid TOML basic-string escapes.
    return json.dumps(value, ensure_ascii=False)


def toml_array(values: list[str]) -> str:
    if not values:
        return "[]"
    return "[\n" + "".join(f"    {_string(v)},\n" for v in values) + "]"


def _comment(key: str) -> str:
    return f"# {t(f'config.file.{key}')}"


def render_config(answers: ConfigAnswers) -> str:
    """TOML text for `answers`; every label matches its own name."""
    lines = [
        _comment("header"),
        "",
        _comment("mode"),
        f"mode = {_string(answers.mode)}",
        "",
        _comment("folders"),
        f"allowed_folders = {toml_array([str(p) for p in answers.allowed_folders])}",
        "excluded_paths = []",
        "",
        f"default_gateway = {_string(GATEWAY_NAME)}",
        "eval_journal = false",
        "",
        _comment("language"),
        'language = "auto"',
        "",
        f"[gateways.{GATEWAY_NAME}]",
        'type = "openai"',
        f"base_url = {_string(answers.base_url)}",
        f"model = {_string(answers.model)}",
    ]
    if answers.api_key:
        lines += [_comment("api_key"), f"api_key = {_string(answers.api_key)}"]
    lines += [
        "",
        "[enclave]",
        _comment("hosts"),
        f"allowed_hosts = {toml_array(answers.allowed_hosts)}",
        "allowed_plugins = []",
    ]
    if answers.tame_command:
        lines += [
            "",
            "[tasks]",
            _comment("tasks"),
            'store = "tame"',
            f"tame_command = {_string(answers.tame_command)}",
        ]
    outlook = "true" if answers.outlook else "false"
    lines += ["", "[outlook]", _comment("outlook"), f"enabled = {outlook}"]
    for label in answers.excluded_labels:
        lines += [
            "",
            "[[classification.excluded_labels]]",
            f"name = {_string(label)}",
            f"patterns = {toml_array([label])}",
        ]
    return "\n".join(lines) + "\n"
