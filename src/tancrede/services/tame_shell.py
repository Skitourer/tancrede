"""`/tk …` in the chat: the person's own `tk` command, run as typed (SPEC §16).

Tancrède does not interpret the command: every `tk` command works, deletions included,
because the person types it knowingly. Only `tk` can run (argument list, no shell), and
its output is shown, never sent to a model.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from tancrede.adapters.tame import TkOutput
from tancrede.domain.errors import InvalidInput

YES = "y\n"  # tk accepts "y" in every language (`confirm.yes` adds local words)
# tk's yes/no question ends with its choices, "(y/N)" or a translation such as "(o/N)".
QUESTION = re.compile(r"\(\w+/N\)", re.IGNORECASE)


class TypedRunner(Protocol):
    def typed(
        self, args: list[str], answer: str = "", cancelled: Callable[[], bool] = ...
    ) -> TkOutput: ...


@dataclass(frozen=True)
class TkResult:
    arguments: tuple[str, ...]
    output: TkOutput
    asked: bool  # tk asked a yes/no question and, without an answer, did nothing

    @property
    def command(self) -> str:
        return shlex.join(["tk", *self.arguments])


def split_arguments(text: str) -> tuple[str, ...]:
    """Words of `text` as a terminal splits them: quotes group, backslashes stay as typed
    (Windows paths)."""
    lexer = shlex.shlex(text, posix=True)
    lexer.whitespace_split = True
    lexer.escape = ""
    try:
        return tuple(lexer)
    except ValueError:  # an unclosed quote
        raise InvalidInput("tk_quotes") from None


def asked_confirmation(output: str) -> bool:
    return QUESTION.search(output) is not None


class TameShell:
    """Runs typed `tk` commands, then makes Tancrède read the TAME list again."""

    def __init__(self, cli: TypedRunner, refresh: Callable[[], None]) -> None:
        self._cli = cli
        self._refresh = refresh

    def run(
        self,
        arguments: tuple[str, ...],
        confirmed: bool = False,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> TkResult:
        output = self._cli.typed(list(arguments), YES if confirmed else "", cancelled)
        self._refresh()  # whatever the command did, the next read sees it
        asked = not confirmed and output.exit_code is not None and asked_confirmation(output.text)
        return TkResult(arguments, output, asked)
