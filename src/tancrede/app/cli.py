"""Command line: `tancrede check-gateway | index | search | ask | ui | config | shortcut |
uninstall | help | version | credits`,
`--version`; `tancrede-ui` opens the desktop app."""

from __future__ import annotations

import argparse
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
from tancrede.app.uninstall import run_uninstall
from tancrede.config.profiles import Profile, default_profile, repo_root
from tancrede.domain.errors import ConfigError, TancredeError
from tancrede.domain.evidence import Answer, AnswerStatus, Evidence
from tancrede.i18n import t, translate_argparse
from tancrede.policy.mode_switch import ModePrompt

REPLY_PREVIEW_CHARS = 60
EXCERPT_CHARS = 160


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


def _index(ctx: AppContext) -> int:
    report = ctx.index.refresh()
    print(
        t(
            "index.report",
            profile=ctx.profile.value,
            indexed=report.indexed,
            unchanged=report.unchanged,
            excluded=report.excluded,
            non_extractable=report.non_extractable,
            removed=report.removed,
        )
    )
    for notice in ctx.notices:
        print(t(notice))
    if ctx.settings.outlook.enabled and not ctx.notices:
        print(t("index.emails", count=report.emails))
    if report.mail_unavailable:
        print(t("index.mail_unavailable"))
        return 1
    return 0


def _excerpt(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= EXCERPT_CHARS else flat[: EXCERPT_CHARS - 1] + "…"


def _search(ctx: AppContext, query: str) -> int:
    hits = ctx.search.search(query)
    if not hits:
        print(t("search.none"))
        return 0
    for hit in hits:
        print(t("search.hit", path=hit.path_ref, locator=hit.locator, version=hit.source_version))
        print(f"    {_excerpt(hit.text)}")
    return 0


def _print_evidence(evidence: Sequence[Evidence]) -> None:
    print(t("ask.sources"))
    for item in evidence:
        print(
            t(
                "ask.source",
                id=item.id,
                path=item.path_ref,
                locator=item.locator,
                version=item.source_version,
            )
        )
        print(f"    {_excerpt(item.excerpt)}")


def _print_contradictions(answer: Answer) -> None:
    for contradiction in answer.contradictions:
        print(t("ask.contradiction", subject=", ".join(contradiction.subject)))
        for claim in contradiction.claims:
            print(t("ask.claim", date=claim.value.isoformat(), id=claim.evidence_id))


def _ask(ctx: AppContext, question: str) -> int:
    answer = ctx.conversation.ask(question)
    if answer.status is AnswerStatus.NO_EVIDENCE:
        print(t("ask.no_evidence"))
        return 0
    if answer.status is AnswerStatus.DEGRADED:
        print(t("ask.degraded"))
    else:
        if answer.status is AnswerStatus.UNSUPPORTED:
            print(t("ask.unsupported"))
        print(answer.text)
        if answer.removed_citations:
            print(t("ask.removed", ids=", ".join(answer.removed_citations)))
    _print_contradictions(answer)
    _print_evidence(answer.evidence)
    return 0


def confirm_in_terminal(prompt: ModePrompt, destinations: str) -> bool:
    """Blocking mode question (T-MODE-05/06); refused when nobody can answer."""
    print(t(f"mode.{prompt.value}", destinations=destinations))
    if not sys.stdin.isatty():
        print(t("mode.non_interactive"))
        return False
    return input(t("mode.confirm_question")).strip().lower() in YES_ANSWERS


def _shortcut(remove: bool, environ: Mapping[str, str]) -> int:
    """Create or remove the Start menu shortcut / desktop entry of the app."""
    try:
        if remove:
            removed = remove_shortcut(environ, sys.platform)
            print(t("shortcut.removed", path=removed) if removed else t("shortcut.none"))
            return 0
        launcher = launcher_path(sys.argv[0], sys.platform)
        path = create_shortcut(environ, sys.platform, launcher, t("shortcut.comment"))
    except (TancredeError, OSError) as exc:
        print(t("shortcut.failed", message=exc), file=sys.stderr)
        return 1
    print(t("shortcut.created", path=path))
    return 0


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    environ = os.environ if environ is None else environ
    i18n.set_locale(
        i18n.choose_locale("auto", i18n.system_locale(environ))
    )  # until the settings are read
    args = build_parser().parse_args(argv)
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
        return run_config(args, profile, environ, TerminalConsole(), confirm_in_terminal)
    if args.command == "help":
        build_parser().parse_args([*args.topic, "--help"])  # prints, then exits
    if args.command in ("version", "credits"):
        lines = version_lines(sys.prefix, repo_root()) if args.command == "version" else []
        print("\n".join(lines or credits_lines()))
        return 0
    if args.command == "uninstall":
        if profile is not Profile.REAL:
            print(t("uninstall.real_only"), file=sys.stderr)
            return 2
        return run_uninstall(
            environ,
            TerminalConsole(),
            sys.platform,
            sys.prefix,
            Path.home(),
            date.today(),
            keep_data=args.keep_data,
        )
    if args.command == "shortcut":
        return _shortcut(args.remove, environ)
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
                return check_gateways(ctx, args.gateway)
            if args.command == "index":
                return _index(ctx)
            if args.command == "search":
                return _search(ctx, args.query)
            if args.command == "ask":
                return _ask(ctx, args.question)
        finally:
            ctx.close()
    except (ConfigError, TancredeError) as exc:
        print(t("error.startup", message=exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())


def ui_main() -> int:
    """`tancrede-ui`: the desktop app, started without console window (Start menu, .desktop)."""
    return main(["ui"])
