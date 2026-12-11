"""Terminal output: colours and symbols only in a terminal that can show them."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from tancrede.app.cli import main
from tancrede.app.terminal import Terminal, Tone, display_names, terminal_for, wants_color


class FakeTty(io.StringIO):
    def __init__(self, encoding: str = "utf-8") -> None:
        super().__init__()
        self._encoding = encoding

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return self._encoding

    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize(
    ("tty", "environ", "expected"),
    [
        (True, {}, True),
        (False, {}, False),
        (True, {"NO_COLOR": "1"}, False),
        (True, {"TERM": "dumb"}, False),
        (False, {"FORCE_COLOR": "1"}, True),
        (True, {"NO_COLOR": "1", "FORCE_COLOR": "1"}, False),
    ],
)
def test_wants_color(tty: bool, environ: dict[str, str], expected: bool) -> None:
    stream = FakeTty() if tty else io.StringIO()
    assert wants_color(stream, environ) is expected


def test_plain_terminal_writes_text_as_is() -> None:
    term = Terminal()
    assert term.line("OK", Tone.OK) == "OK"
    assert term.cite("date [E1]") == "date [E1]"


def test_colour_terminal_paints_symbols_and_citations() -> None:
    term = Terminal(color=True, symbols=True)
    assert term.line("OK", Tone.OK) == "\x1b[32m✓ OK\x1b[0m"
    assert term.line("note") == "note"
    assert term.cite("le 15 mars [E2].") == "le 15 mars \x1b[36m[E2]\x1b[0m."


def test_symbols_need_an_encoding_that_writes_them() -> None:
    term = terminal_for(FakeTty("cp1252"), {}, "linux")
    assert term.color and not term.symbols
    assert term.line("Erreur", Tone.ERROR) == "\x1b[31mErreur\x1b[0m"
    assert terminal_for(FakeTty("utf-8"), {}, "linux").symbols


def test_redirected_output_stays_plain() -> None:
    term = terminal_for(io.StringIO(), {}, "linux")
    assert not term.color and not term.symbols


def test_excerpt_wraps_to_the_width_on_two_lines_at_most() -> None:
    lines = Terminal(width=50).excerpt("word " * 100, indent=4)
    assert len(lines) == 2
    assert all(line.startswith("    ") and len(line) <= 50 for line in lines)
    assert lines[-1].endswith("…")


def test_display_names_keep_the_path_only_for_twins() -> None:
    names = display_names(
        [r"C:\docs\a\plan.md", r"C:\docs\b\plan.md", "/home/x/notes.md", "note:3"]
    )
    assert names == {
        r"C:\docs\a\plan.md": r"C:\docs\a\plan.md",
        r"C:\docs\b\plan.md": r"C:\docs\b\plan.md",
        "/home/x/notes.md": "notes.md",
        "note:3": "note:3",
    }


def test_ask_names_sources_by_file_name(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--profile", "dev", "index"]) == 0
    assert main(["--profile", "dev", "ask", "When is the Orion prototype review?"]) == 0
    out = capsys.readouterr().out
    assert "orion_kickoff.md  para:1-3 · version 1" in out
    assert str(repo) not in out and "\x1b[" not in out  # plain text when redirected


def test_progress_rewrites_one_line_in_an_interactive_terminal() -> None:
    # Bug: `tancrede index` showed nothing for minutes, so it looked stuck.
    stream = io.StringIO()
    term = Terminal(width=40, stream=stream, interactive=True)
    term.progress("12 files read — a_rather_long_file_name_for_a_report.pdf")
    term.progress("13 files read — b.md")
    term.end_progress()
    lines = stream.getvalue().split("\r")
    assert lines[1] == "12 files read — a_rather_long_file_nam…"  # 39 columns
    assert lines[2] == "13 files read — b.md".ljust(39)  # covers the longer line
    assert lines[-1] == ""  # the next message starts on a clean line


def test_progress_is_silent_when_redirected() -> None:
    stream = io.StringIO()
    term = Terminal(stream=stream)
    term.progress("12 files read")
    term.end_progress()
    assert stream.getvalue() == ""
