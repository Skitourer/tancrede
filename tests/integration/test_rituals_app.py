"""Rituals in the running app (T-RITUAL-03): opening and chat commands."""

from __future__ import annotations

from pathlib import Path

from tancrede.domain.rituals import Energy, RitualKind
from tancrede.services.assistant_service import ReplyKind
from tancrede.ui.presenters import reply_html
from tests.helpers_app import open_app, write_config


def test_t_ritual_03_opening_ritual_and_commands(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home, rituals="")  # default configuration: every ritual on
    ctx = open_app(home)
    try:
        first = ctx.assistant.opening_brief()
        assert first.kind is ReplyKind.RITUAL and first.ritual is not None
        assert first.ritual.kind is RitualKind.WEEKLY  # first opening of the week
        assert "Revue de la semaine" in reply_html(first)
        for command, kind, title in (
            ("/matin", RitualKind.MORNING, "Plan du matin"),
            ("/soir", RitualKind.EVENING, "Bilan du soir"),
            ("/semaine", RitualKind.WEEKLY, "Revue de la semaine"),
        ):
            reply = ctx.agent.turn(command).legacy
            assert reply is not None and reply.ritual is not None
            assert reply.ritual.kind is kind and title in reply_html(reply)
    finally:
        ctx.close()


def test_rituals_off_keep_the_daily_brief(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home)  # test default: rituals off
    ctx = open_app(home)
    try:
        assert ctx.assistant.opening_brief().kind is ReplyKind.BRIEF
    finally:
        ctx.close()


def test_t_energy_01_check_in_by_command(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home, rituals="[rituals]\nenergy = true\n")
    ctx = open_app(home)
    try:
        morning = ctx.agent.turn("/matin").legacy
        assert morning is not None and morning.ritual is not None and morning.ritual.ask_energy
        assert "Comment est votre énergie" in reply_html(morning)
        low = ctx.agent.turn("/energie basse").legacy
        assert low is not None and low.ritual is not None
        assert low.ritual.energy is Energy.LOW and not low.ritual.ask_energy
        assert "Énergie basse" in reply_html(low)
        assert ctx.agent.turn("/energie ?").local == "commands.bad_energy"
    finally:
        ctx.close()


def test_energy_not_asked_when_off(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home, rituals="")
    ctx = open_app(home)
    try:
        morning = ctx.agent.turn("/matin").legacy
        assert morning is not None and morning.ritual is not None
        assert not morning.ritual.ask_energy
    finally:
        ctx.close()
