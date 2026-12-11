"""`/tk`: splitting what the person typed, tk's questions, Cancel and the answer."""

from __future__ import annotations

import sys

import pytest

from tancrede.adapters.tame import TameCli
from tancrede.domain.errors import InvalidInput
from tancrede.services.chat_commands import CommandKind, parse_command
from tancrede.services.tame_shell import asked_confirmation, split_arguments


def test_arguments_split_like_a_terminal() -> None:
    assert split_arguments('add project:Orion -- "Réserver le banc"') == (
        "add",
        "project:Orion",
        "--",
        "Réserver le banc",
    )
    assert split_arguments(r"print --file C:\Temp\tasks.txt") == (
        "print",
        "--file",
        r"C:\Temp\tasks.txt",
    )
    assert split_arguments("") == ()
    with pytest.raises(InvalidInput):
        split_arguments('add -- "open')


def test_tk_questions_are_recognised_in_any_language() -> None:
    assert asked_confirmation("Delete task 1 'Plan'? (y/N) \nCancelled: no task changed.")
    assert asked_confirmation("Supprimer la tâche 1 ? (o/N) ")
    assert not asked_confirmation("ID  Description\n1   Plan (draft)")


def test_tk_is_a_chat_command() -> None:
    command = parse_command("/tk 3 done")
    assert command is not None and command.kind is CommandKind.TAME and command.value == "3 done"


PYTHON = sys.executable


def test_typed_command_receives_the_answer() -> None:
    cli = TameCli(PYTHON)
    script = "print(input('Delete? (y/N) ') == 'y')"
    assert cli.typed(["-c", script], answer="y\n").text.endswith("True")
    assert "EOFError" in cli.typed(["-c", script]).text  # end of input: no answer


def test_typed_command_stops_on_cancel_and_timeout() -> None:
    cli = TameCli(PYTHON)
    sleeping = ["-c", "import time; time.sleep(30)"]
    stopped = cli.typed(sleeping, cancelled=lambda: True)
    assert stopped.exit_code is None and not stopped.timed_out
    late = cli.typed(sleeping, timeout=0.5)
    assert late.exit_code is None and late.timed_out
