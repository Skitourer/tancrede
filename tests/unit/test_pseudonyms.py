"""Pseudonyms of addresses and header names sent to models (SPEC §5, T-PSEUDO-01/02)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tancrede.domain.task_kind import TaskKind
from tancrede.models.router import ModelRouter
from tancrede.models.types import ModelRequest
from tancrede.persistence.pseudonym_repository import PseudonymRepository
from tancrede.policy.pseudonyms import Pseudonymizer, header_names
from tests.helpers_agent import ScriptedGateway
from tests.helpers_app import open_app, write_config


@pytest.fixture
def pseudonyms(memory_db: sqlite3.Connection) -> Pseudonymizer:
    return Pseudonymizer(PseudonymRepository(memory_db))


def test_addresses_get_stable_tokens_and_come_back(pseudonyms: Pseudonymizer) -> None:
    text = (
        "Write to alex.martin@orion.example, cc Sam.Durand@Fictive.test"
        " and alex.martin@orion.example."
    )
    masked = pseudonyms.mask(text)
    assert "@" not in masked
    assert masked == "Write to [email-1], cc [email-2] and [email-1]."
    assert pseudonyms.unmask(masked) == text


def test_header_names_masked_everywhere_once_registered(pseudonyms: Pseudonymizer) -> None:
    assert pseudonyms.mask("Alex Martin said yes") == "Alex Martin said yes"
    pseudonyms.register_headers(["Alex Martin", "Sam Durand; Camille Petit-Roux"])
    masked = pseudonyms.mask("alex  martin and Camille Petit-Roux met; Alexandra stayed.")
    assert masked == "[person-1] and [person-3] met; Alexandra stayed."
    assert (
        pseudonyms.unmask("Ask [person-3] or [Person-1].")
        == "Ask Camille Petit-Roux or Alex Martin."
    )


def test_unknown_tokens_are_left_as_written(pseudonyms: Pseudonymizer) -> None:
    assert (
        pseudonyms.unmask("Send to [email-99] and [person-4]")
        == "Send to [email-99] and [person-4]"
    )


def test_header_names_skip_short_names_and_bare_addresses() -> None:
    fields = "'Alex Martin'; IT; sam@fictive.test;\nDominique Leroy"
    assert header_names(fields) == ["Alex Martin", "Dominique Leroy"]
    assert header_names("Email; Person") == []  # would match inside tokens


def test_t_pseudo_01_router_sends_no_address_and_answers_in_clear(
    pseudonyms: Pseudonymizer,
) -> None:
    pseudonyms.register_headers(["Alex Martin"])
    gateway = ScriptedGateway(["Reply to [person-1] at [email-2]."])  # one numbering
    router = ModelRouter({"scripted": gateway}, "scripted", mask=pseudonyms)
    request = ModelRequest(
        TaskKind.AGENT, prompt="From: Alex Martin <alex@orion.example>", system="Alex Martin"
    )
    response = router.complete(request)
    sent = gateway.calls[0]
    assert sent.prompt == "From: [person-1] <[email-2]>" and sent.system == "[person-1]"
    assert response.text == "Reply to Alex Martin at alex@orion.example."


def test_bootstrap_always_wires_the_pseudonyms(tmp_path: Path) -> None:
    home = tmp_path / "home"
    write_config(home)
    ctx = open_app(home)
    try:
        assert ctx.router.masks
    finally:
        ctx.close()


def test_known_address_only_after_it_was_seen(pseudonyms: Pseudonymizer) -> None:
    assert not pseudonyms.known_address("sam.durand@orion.example")
    pseudonyms.mask("Écrire à Sam.Durand@orion.example")
    assert pseudonyms.known_address("sam.durand@orion.example")  # case does not matter
    assert not pseudonyms.known_address("other@orion.example")  # asking registers nothing
    assert not pseudonyms.known_address("other@orion.example")


def test_tokens_written_without_brackets_come_back(pseudonyms: Pseudonymizer) -> None:
    # Bug: the model wrote "**person-1**" (no brackets) and the person saw the token.
    pseudonyms.register_headers(["Alex Martin"])
    masked = pseudonyms.mask("Alex Martin, alex.martin@orion.example")
    person, email = (token.strip("[]") for token in masked.split(", "))
    answer = f"From **{person}** ({email}), not {person}2 nor my-{person}."
    assert pseudonyms.unmask(answer) == (
        f"From **Alex Martin** (alex.martin@orion.example), not {person}2 nor my-{person}."
    )
