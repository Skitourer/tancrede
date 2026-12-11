"""`tancrede index`, also offered at the end of `tancrede config init`."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from tancrede.app.bootstrap import AppContext
from tancrede.app.terminal import Tone
from tancrede.i18n import t


class IndexOutput(Protocol):
    def say(self, text: str, tone: Tone | None = None) -> None: ...
    def progress(self, text: str) -> None: ...
    def end_progress(self) -> None: ...


def run_index(ctx: AppContext, term: IndexOutput) -> int:
    """Read the allowed folders and emails with a progress line, then print the report."""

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
