"""Command line: `tancrede check-gateway | index | search | ask`, `tancrede --version`."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from tancrede import __version__
from tancrede.app.bootstrap import AppContext, bootstrap
from tancrede.config.profiles import Profile, default_profile, repo_root
from tancrede.domain.errors import ConfigError, ModelUnavailable, TancredeError
from tancrede.domain.evidence import Answer, AnswerStatus, Evidence
from tancrede.domain.task_kind import TaskKind
from tancrede.i18n import t
from tancrede.models import ModelRequest
from tancrede.policy.mode_switch import ModePrompt

REPLY_PREVIEW_CHARS = 60
EXCERPT_CHARS = 160


def _parser() -> argparse.ArgumentParser:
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
    return parser


def _check_gateway(ctx: AppContext, only: str | None) -> int:
    router = ctx.router
    names = [only] if only else router.gateway_names
    print(t("check.header", profile=ctx.profile.value, mode=ctx.settings.mode, count=len(names)))
    request = ModelRequest(task_kind=TaskKind.ANSWER, prompt=t("check.prompt"), max_tokens=16)
    failures = 0
    for name in names:
        if name not in router.gateway_names:
            print(t("check.unknown", name=name))
            failures += 1
            continue
        hosts = ", ".join(sorted(router.endpoint_hosts(name))) or t("check.no_hosts")
        try:
            response = router.complete_with(name, request)
        except ModelUnavailable as exc:
            print(t("check.failed", name=name, hosts=hosts, error=exc))
            failures += 1
            continue
        reply = " ".join(response.text.split())[:REPLY_PREVIEW_CHARS]
        print(
            t(
                "check.ok",
                name=name,
                hosts=hosts,
                ms=response.latency_ms,
                model=response.model,
                reply=reply,
            )
        )
    return 1 if failures else 0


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


def confirm_in_terminal(prompt: ModePrompt) -> bool:
    """Blocking mode question (T-MODE-05/06); refused when nobody can answer."""
    print(t(f"mode.{prompt.value}"))
    if not sys.stdin.isatty():
        print(t("mode.non_interactive"))
        return False
    return input(t("mode.confirm_question")).strip().lower() in {"oui", "o", "yes", "y"}


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    raw_profile = args.profile or default_profile(os.environ, repo_root())
    try:
        profile = Profile(raw_profile)
    except ValueError:
        print(t("error.bad_profile", value=raw_profile), file=sys.stderr)
        return 2
    if args.config is not None and profile is not Profile.DEV:
        print(t("error.config_only_dev"), file=sys.stderr)
        return 2
    if args.command == "ui":
        from tancrede.ui.app import run_ui  # Qt is loaded only for the desktop app

        return run_ui(profile, args.config)
    try:
        ctx = bootstrap(profile, config_path=args.config, confirm_mode=confirm_in_terminal)
        if ctx.mode_overridden:
            print(t("mode.stays_enclave"))
        try:
            if args.command == "check-gateway":
                return _check_gateway(ctx, args.gateway)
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
