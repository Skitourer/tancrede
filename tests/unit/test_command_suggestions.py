"""Completion of direct chat commands (pure): what is proposed for what is typed."""

from __future__ import annotations

from tancrede.services.chat_commands import CommandKind, command_catalogue, parse_command, suggest


def _usages(text: str) -> list[str]:
    return [entry.usage for entry in suggest(text)]


def test_slash_lists_the_top_level_commands_only() -> None:
    usages = _usages("/")
    assert {"/aide", "/nouvelle", "/oublier", "/perso", "/perso profil "} <= set(usages)
    assert not any(usage.startswith("/perso humour") for usage in usages)


def test_values_appear_once_the_dimension_is_typed() -> None:
    assert _usages("/perso hu") == ["/perso humour "]
    assert "/perso humour 2" in _usages("/perso humour ")
    assert "/perso humour " not in _usages("/perso humour ")  # already typed
    assert _usages("/PERSO TUTOIEMENT v") == ["/perso tutoiement vous"]


def test_presets_after_the_preset_word() -> None:
    assert "/perso profil équilibré" in _usages("/perso profil equi")


def test_no_suggestion_for_plain_text_or_several_lines() -> None:
    assert _usages("bonjour") == [] and _usages("/aide\nsuite") == []


def test_every_complete_suggestion_is_a_valid_command() -> None:
    for entry in command_catalogue():
        if entry.complete:
            command = parse_command(entry.usage)
            assert command is not None and command.kind is not CommandKind.INVALID, entry.usage
