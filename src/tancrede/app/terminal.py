"""Terminal output: colours, symbols and wrapping in an interactive terminal only.

Plain text when the output is redirected or `NO_COLOR` is set (https://no-color.org),
so logs and pipes stay as before; `FORCE_COLOR` forces colours. Standard library only:
ANSI codes, which Windows consoles understand once virtual terminal mode is on.
"""

from __future__ import annotations

import ctypes
import re
import shutil
import sys
import textwrap
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, TextIO

from tancrede.domain.evidence import model_source_name

MAX_WIDTH = 100
CITATION = re.compile(r"\[E\d+\]")


class Tone(StrEnum):
    TITLE = "title"
    OK = "ok"
    WARN = "warn"
    ERROR = "error"
    ACCENT = "accent"
    MUTED = "muted"


CODES = {
    Tone.TITLE: "1",
    Tone.OK: "32",
    Tone.WARN: "33",
    Tone.ERROR: "31",
    Tone.ACCENT: "36",
    Tone.MUTED: "2",
}
SYMBOLS = {Tone.OK: "✓ ", Tone.WARN: "⚠ ", Tone.ERROR: "✗ "}


class Say(Protocol):
    """Writes one message line, coloured by its tone when the terminal allows it."""

    def __call__(self, text: str, tone: Tone | None = None) -> None: ...


@dataclass(frozen=True)
class Terminal:
    """How to write to one output stream."""

    color: bool = False
    width: int = MAX_WIDTH
    symbols: bool = False  # ✓ ⚠ ✗ only when the stream's encoding can write them
    stream: TextIO | None = None  # None: sys.stdout at the time of writing
    interactive: bool = False  # a person watches: progress lines are worth writing

    def paint(self, text: str, tone: Tone | None) -> str:
        if not self.color or tone is None or not text:
            return text
        return f"\x1b[{CODES[tone]}m{text}\x1b[0m"

    def line(self, text: str, tone: Tone | None = None) -> str:
        """A message line: a symbol for OK / warning / error, then the coloured text."""
        symbol = SYMBOLS.get(tone, "") if self.symbols and tone is not None else ""
        return self.paint(symbol + text, tone)

    def cite(self, text: str) -> str:
        """Citation markers `[E1]` in the accent colour."""
        if not self.color:
            return text
        return CITATION.sub(lambda match: self.paint(match.group(0), Tone.ACCENT), text)

    def excerpt(self, text: str, indent: int = 6, lines: int = 2) -> list[str]:
        """An excerpt on at most `lines` lines of the terminal width, dimmed."""
        width = max(40, self.width - indent)
        flat = textwrap.shorten(" ".join(text.split()), width * lines, placeholder=" …")
        prefix = " " * indent
        return [prefix + self.paint(part, Tone.MUTED) for part in textwrap.wrap(flat, width)]

    def say(self, text: str, tone: Tone | None = None) -> None:
        print(self.line(text, tone), file=self.stream or sys.stdout)

    def progress(self, text: str) -> None:
        """Rewrite the current line with `text` (cut to the width); nothing when redirected."""
        if not self.interactive:
            return
        width = self.width - 1  # the last column would wrap on some consoles
        shown = text if len(text) <= width else text[: width - 1] + "…"
        stream = self.stream or sys.stdout
        stream.write("\r" + shown.ljust(width))  # spaces, not ANSI: plain Windows consoles
        stream.flush()

    def end_progress(self) -> None:
        """Clear the progress line so the next message starts on a clean line."""
        if self.interactive:
            stream = self.stream or sys.stdout
            stream.write("\r" + " " * (self.width - 1) + "\r")
            stream.flush()


def wants_color(stream: TextIO, environ: Mapping[str, str]) -> bool:
    if environ.get("NO_COLOR"):
        return False
    if environ.get("FORCE_COLOR"):
        return True
    return stream.isatty() and environ.get("TERM") != "dumb"


def terminal_for(
    stream: TextIO, environ: Mapping[str, str], platform: str = sys.platform
) -> Terminal:
    """The terminal settings for this stream and environment."""
    color = wants_color(stream, environ)
    if color and platform == "win32":
        # A console that refuses ANSI would show raw codes; FORCE_COLOR is the person's call.
        color = _enable_windows_ansi() or bool(environ.get("FORCE_COLOR"))
    width = min(MAX_WIDTH, shutil.get_terminal_size((MAX_WIDTH, 24)).columns)
    symbols = color and _can_write(stream, "".join(SYMBOLS.values()))
    return Terminal(color, width, symbols, stream, stream.isatty())


def display_names(path_refs: Iterable[str]) -> dict[str, str]:
    """Short source names for the terminal: the file name, unless two sources share it."""
    refs = list(dict.fromkeys(path_refs))
    names = {ref: model_source_name(ref) for ref in refs}
    taken = list(names.values())
    return {ref: name if taken.count(name) == 1 else ref for ref, name in names.items()}


def _can_write(stream: TextIO, text: str) -> bool:
    try:
        text.encode(stream.encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def _enable_windows_ansi() -> bool:  # pragma: no cover - depends on the Windows console
    """Turn on ANSI escape handling of the Windows console; False if it refuses."""
    if sys.platform != "win32":
        return False
    std_output, virtual_terminal = -11, 0x0004
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.GetStdHandle(std_output)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | virtual_terminal))
    except (AttributeError, OSError):
        return False
