"""Command line: `tancrede check-gateway | index | search | ask | ui | config | shortcut |
uninstall | help | version | credits`,
`--version`; `tancrede-ui` opens the desktop app."""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from tancrede import __version__, i18n
from tancrede.adapters.desktop_shortcut import create_shortcut, launcher_path, remove_shortcut
from tancrede.app.about import credits_lines, version_lines
from tancrede.app.bootstrap import AppContext, bootstrap
from tancrede.app.config_commands import YES_ANSWERS, TerminalConsole, add_config_parser, run_config
from tancrede.app.gateway_check import check_gateways
from tancrede.app.terminal import Terminal, Tone, display_names, terminal_for
from tancrede.app.uninstall import run_uninstall
from tancrede.config.profiles import Profile, default_profile, repo_root
from tancrede.domain.errors import ConfigError, TancredeError
from tancrede.domain.evidence import Answer, AnswerStatus, Evidence
from tancrede.i18n import t, translate_argparse
from tancrede.policy.mode_switch import ModePrompt

REPLY_PREVIEW_CHARS = 60
log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    translate_argparse()
    parser = argparse.ArgumentParser(prog="tancrede", description=t("cli.description"))
    parser.add_argument("--version", action="version", version=f"tancrede {__version__}")
    parser.add_argument("--profile", choices=[p.value for p in Profile], help=t("cli.profile_help"))
    parser.add_argument("--config", type=Path, help=t("cli.config_help"))
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check-gateway", help=t("cli.check_help"))
    check.add_argument("--gateway", help=t("cli.gateway_help"))
    sub.add_parser("index", help=t("cli.index_help"))
    search = sub.add_parser("search", help=t("cli.search_help"))
    search.add_argument("query", help=t("cli.query_help"))
    ask = sub.add_parser("ask", help=t("cli.ask_help"))
    ask.add_argument("question", help=t("cli.question_help"))
    sub.add_parser("ui", help=t("cli.ui_help"))
    shortcut = sub.add_parser("shortcut", help=t("cli.shortcut_help"))
    shortcut.add_argument("--remove", action="store_true", help=t("cli.shortcut_remove_help"))
    help_command = sub.add_parser("help", help=t("cli.help_help"))
    help_command.add_argument("topic", nargs="*", help=t("cli.help_topic_help"))
    sub.add_parser("version", help=t("cli.version_cmd_help"))
    sub.add_parser("credits", help=t("cli.credits_help"))
    uninstall = sub.add_parser("uninstall", help=t("cli.uninstall_help"))
    uninstall.add_argument("--keep-data", action="store_true", help=t("cli.uninstall_keep_help"))
    add_config_parser(sub)
    sub.metavar = "{" + ",".join(sub.choices) + "}"  # named in errors instead of `command`
    return parser


def _index(ctx: AppContext, term: Terminal) -> int:
    def progress(count: int, path: Path) -> None:
        # Every file, so a slow one stays named while it is read.
        term.progress(t("index.progress", count=count, name=path.name))

    report = ctx.index.refresh(progress)
    term.end_progress()
    term.say(
        t(
            "index.report",
            profile=ctx.profile.value,
            indexed=report.indexed,
            unchanged=report.unchanged,
            excluded=report.excluded,
            non_extractable=report.non_extractable,
            removed=report.removed,
        ),
        Tone.OK,
    )
    for notice in ctx.notices:
        term.say(t(notice), Tone.WARN)
    if ctx.settings.outlook.enabled and not ctx.notices:
        term.say(t("index.emails", count=report.emails))
    if report.mail_unavailable:
        term.say(t("index.mail_unavailable"), Tone.ERROR)
        return 1
    return 0


def _search(ctx: AppContext, query: str, term: Terminal) -> int:
    hits = ctx.search.search(query)
    if not hits:
        term.say(t("search.none"), Tone.WARN)
        return 0
    names = display_names(hit.path_ref for hit in hits)
    for hit in hits:
        name = term.paint(names[hit.path_ref], Tone.TITLE)
        details = term.paint(
            t("search.details", locator=hit.locator, version=hit.source_version), Tone.MUTED
        )
        term.say(f"{name}  {details}")
        for line in term.excerpt(hit.text, indent=4):
            term.say(line)
    return 0


def _print_evidence(evidence: Sequence[Evidence], term: Terminal) -> None:
    term.say("")
    term.say(t("ask.sources"), Tone.TITLE)
    names = display_names(item.path_ref for item in evidence)
    for item in evidence:
        marker = term.paint(f"[{item.id}]", Tone.ACCENT)
        details = term.paint(
            t("search.details", locator=item.locator, version=item.source_version), Tone.MUTED
        )
        term.say(f"  {marker} {names[item.path_ref]}  {details}")
        for line in term.excerpt(item.excerpt, indent=7):
            term.say(line)


def _print_contradictions(answer: Answer, term: Terminal) -> None:
    for contradiction in answer.contradictions:
        term.say("")
        term.say(t("ask.contradiction", subject=", ".join(contradiction.subject)), Tone.WARN)
        for claim in contradiction.claims:
            marker = term.paint(f"[{claim.evidence_id}]", Tone.ACCENT)
            term.say(f"  • {claim.value.isoformat()}  {marker}")


def _ask(ctx: AppContext, question: str, term: Terminal) -> int:
    answer = ctx.conversation.ask(question)
    if answer.status is AnswerStatus.NO_EVIDENCE:
        term.say(t("ask.no_evidence"), Tone.WARN)
        return 0
    if answer.status is AnswerStatus.DEGRADED:
        term.say(t("ask.degraded"), Tone.WARN)
    else:
        if answer.status is AnswerStatus.UNSUPPORTED:
            term.say(t("ask.unsupported"), Tone.WARN)
        term.say("")
        term.say(term.cite(answer.text))
        if answer.removed_citations:
            term.say(t("ask.removed", ids=", ".join(answer.removed_citations)), Tone.WARN)
    _print_contradictions(answer, term)
    _print_evidence(answer.evidence, term)
    return 0


def _about(command: str, term: Terminal) -> int:
    """`version` and `credits`: the first line and section headings in bold."""
    lines = version_lines(sys.prefix, repo_root()) if command == "version" else credits_lines()
    for index, text in enumerate(lines):
        heading = index == 0 or text.endswith(":")
        term.say(text, Tone.TITLE if heading else None)
    return 0


def confirm_in_terminal(prompt: ModePrompt, destinations: str) -> bool:
    """Blocking mode question (T-MODE-05/06); refused when nobody can answer."""
    print(t(f"mode.{prompt.value}", destinations=destinations))
    if not sys.stdin.isatty():
        print(t("mode.non_interactive"))
        return False
    return input(t("mode.confirm_question")).strip().lower() in YES_ANSWERS


def _shortcut(remove: bool, environ: Mapping[str, str], term: Terminal) -> int:
    """Create or remove the Start menu shortcut / desktop entry of the app."""
    try:
        if remove:
            removed = remove_shortcut(environ, sys.platform)
            if removed:
                term.say(t("shortcut.removed", path=removed), Tone.OK)
            else:
                term.say(t("shortcut.none"))
            return 0
        launcher = launcher_path(sys.argv[0], sys.platform)
        path = create_shortcut(environ, sys.platform, launcher, t("shortcut.comment"))
    except (TancredeError, OSError) as exc:
        errors = terminal_for(sys.stderr, environ)
        errors.say(t("shortcut.failed", message=exc), Tone.ERROR)
        return 1
    term.say(t("shortcut.created", path=path), Tone.OK)
    return 0


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    environ = os.environ if environ is None else environ
    i18n.set_locale(
        i18n.choose_locale("auto", i18n.system_locale(environ))
    )  # until the settings are read
    args = build_parser().parse_args(argv)
    term = terminal_for(sys.stdout, environ)
    raw_profile = args.profile or default_profile(environ, repo_root())
    try:
        profile = Profile(raw_profile)
    except ValueError:
        print(t("error.bad_profile", value=raw_profile), file=sys.stderr)
        return 2
    if args.config is not None and profile is not Profile.DEV:
        print(t("error.config_only_dev"), file=sys.stderr)
        return 2
    if args.command == "config":
        return run_config(args, profile, environ, TerminalConsole(term), confirm_in_terminal)
    if args.command == "help":
        build_parser().parse_args([*args.topic, "--help"])  # prints, then exits
    if args.command in ("version", "credits"):
        return _about(args.command, term)
    if args.command == "uninstall":
        if profile is not Profile.REAL:
            print(t("uninstall.real_only"), file=sys.stderr)
            return 2
        return run_uninstall(
            environ,
            TerminalConsole(term),
            sys.platform,
            sys.prefix,
            Path.home(),
            date.today(),
            keep_data=args.keep_data,
        )
    if args.command == "shortcut":
        return _shortcut(args.remove, environ, term)
    if args.command == "ui":
        from tancrede.ui.app import run_ui  # Qt is loaded only for the desktop app

        return run_ui(profile, args.config)
    try:
        ctx = bootstrap(
            profile, environ=environ, config_path=args.config, confirm_mode=confirm_in_terminal
        )
        if ctx.mode_overridden:
            print(t("mode.stays_enclave"))
        try:
            if args.command == "check-gateway":
                return check_gateways(ctx, args.gateway, term.say)
            if args.command == "index":
                return _index(ctx, term)
            if args.command == "search":
                return _search(ctx, args.query, term)
            if args.command == "ask":
                return _ask(ctx, args.question, term)
        finally:
            ctx.close()
    except (ConfigError, TancredeError) as exc:
        print(t("error.startup", message=exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())


class _DiscardedOutput(io.TextIOBase):
    """Stands for the missing console of the GUI launcher; what is written is dropped."""

    def write(self, text: str) -> int:
        return len(text)


def ui_main() -> int:
    """`tancrede-ui`: the desktop app, started without console window (Start menu, .desktop)."""
    # The Windows GUI launcher (pythonw) has no console: sys.stdout and sys.stderr are None
    # and the first write or terminal check would crash before any window opens.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, _DiscardedOutput())
    try:
        return main(["ui"])
    except Exception as exc:  # nobody sees a traceback here: say it in a dialog
        log.exception("ui.startup_failed")
        from tancrede.ui.app import show_startup_failure

        show_startup_failure(exc)
        return 1
