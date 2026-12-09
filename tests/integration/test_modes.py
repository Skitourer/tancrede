"""T-MODE-05 / T-MODE-06 at startup, with the profile database."""

from __future__ import annotations

from pathlib import Path

import pytest

from tancrede.app.destinations import destinations_text
from tancrede.domain.errors import ModeViolation
from tancrede.persistence.database import open_database
from tancrede.persistence.mode_repository import ModeRepository
from tancrede.policy.mode_switch import ModePrompt
from tests.helpers_app import open_app, write_config


def _history(home: Path) -> list[tuple[str | None, str]]:
    conn = open_database(home / "tancrede.db")
    try:
        return [(c.from_mode, c.to_mode) for c in ModeRepository(conn).history()]
    finally:
        conn.close()


def _accept(prompt: ModePrompt, destinations: str) -> bool:
    return True


def test_t_mode_05_first_launch_open_is_blocked_until_acknowledged(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home, mode="open")
    with pytest.raises(ModeViolation):
        open_app(home)
    assert _history(home) == []
    ctx = open_app(home, _accept)
    ctx.close()
    assert ctx.mode == "open" and _history(home) == [(None, "open")]


def test_t_mode_06_switch_without_confirmation_stays_enclave(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home)
    open_app(home).close()
    write_config(home, mode="open")
    ctx = open_app(home)
    ctx.close()
    assert ctx.mode == "enclave" and ctx.mode_overridden
    assert _history(home) == [(None, "enclave")]


def test_t_mode_06_switch_with_confirmation_is_recorded(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home)
    open_app(home).close()
    write_config(home, mode="open")
    asked: list[ModePrompt] = []
    shown: list[str] = []

    def confirm(prompt: ModePrompt, destinations: str) -> bool:
        asked.append(prompt)
        shown.append(destinations)
        return True

    ctx = open_app(home, confirm)
    ctx.close()
    assert ctx.mode == "open" and not ctx.mode_overridden
    assert asked == [ModePrompt.SWITCH_TO_OPEN]
    assert shown == [destinations_text(ctx.destinations)]  # the warning names the model
    assert _history(home) == [(None, "enclave"), ("enclave", "open")]
    write_config(home)  # back to enclave: no question needed
    ctx = open_app(home)
    ctx.close()
    assert _history(home)[-1] == ("open", "enclave")


def test_unconfirmed_open_keeps_enclave_guardrails(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home)
    open_app(home).close()
    remote = (
        'default_gateway = "remote"\n[gateways.remote]\ntype = "openai"\n'
        'base_url = "https://api.example.invalid/v1"\nmodel = "m"\n'
    )
    write_config(home, mode="open", gateways=remote)
    with pytest.raises(ModeViolation):  # still enclave: the remote host is refused
        open_app(home)
