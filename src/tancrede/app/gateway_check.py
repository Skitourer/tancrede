"""`tancrede check-gateway` and `tancrede config check`: is the model reachable?"""

from __future__ import annotations

from tancrede.app.bootstrap import AppContext
from tancrede.app.terminal import Say, Terminal, Tone
from tancrede.domain.errors import ModelUnavailable
from tancrede.domain.task_kind import TaskKind
from tancrede.i18n import t
from tancrede.models import ModelRequest

REPLY_PREVIEW_CHARS = 60


def check_gateways(ctx: AppContext, only: str | None, say: Say | None = None) -> int:
    """Send a fictitious prompt to each gateway and report host, latency and reply."""
    say = say or Terminal().say
    router = ctx.router
    names = [only] if only else router.gateway_names
    say(
        t("check.header", profile=ctx.profile.value, mode=ctx.settings.mode, count=len(names)),
        Tone.TITLE,
    )
    request = ModelRequest(task_kind=TaskKind.ANSWER, prompt=t("check.prompt"), max_tokens=16)
    failures = 0
    for name in names:
        if name not in router.gateway_names:
            say(t("check.unknown", name=name), Tone.ERROR)
            failures += 1
            continue
        hosts = ", ".join(sorted(router.endpoint_hosts(name))) or t("check.no_hosts")
        try:
            response = router.complete_with(name, request)
        except ModelUnavailable as exc:
            say(t("check.failed", name=name, hosts=hosts, error=exc), Tone.ERROR)
            failures += 1
            continue
        reply = " ".join(response.text.split())[:REPLY_PREVIEW_CHARS]
        say(
            t(
                "check.ok",
                name=name,
                hosts=hosts,
                ms=response.latency_ms,
                model=response.model,
                reply=reply,
            ),
            Tone.OK,
        )
    return 1 if failures else 0
