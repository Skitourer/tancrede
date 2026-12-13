"""Text shown to the user, built from domain objects (no source or database access)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from typing import Any

from tancrede.domain.calendar import CalendarEvent, TimeKind
from tancrede.domain.day_load import DayLoad, LoadLevel, Reason, duration
from tancrede.domain.evidence import Answer, AnswerStatus, Evidence
from tancrede.domain.personality import Dimension, PersonalityProfile
from tancrede.domain.projects import Project, Task
from tancrede.domain.proposals import NEW_PROJECT, ActionKind, Proposal, target_id
from tancrede.domain.rituals import Ritual, RitualKind
from tancrede.domain.workload import Priority, TaskItem, Workload
from tancrede.i18n import t
from tancrede.persistence.personality_repository import PersonalityVersion
from tancrede.services.agent_service import AgentReply, Card, CardKind
from tancrede.services.assistant_service import Reply, ReplyKind
from tancrede.services.tame_shell import TkResult

BRIEF_TASKS = 7
FREE_SLOTS_SHOWN = 4  # longer lists do not help to plan the day


def status_label(value: str | None) -> str:
    return t(f"status.{value}") if value else t("status.none")


def answer_html(answer: Answer) -> str:
    """Answer, contradictions and sources; every piece of text is escaped."""
    parts: list[str] = []
    if answer.status is AnswerStatus.NO_EVIDENCE:
        return f"<p><b>{escape(t('ui.conversation.no_evidence'))}</b></p>"
    if answer.status is AnswerStatus.GENERAL:
        body = escape(answer.text).replace("\n", "<br>")
        return f"<p><i>{escape(t('ui.conversation.general'))}</i></p><p>{body}</p>"
    if answer.status is AnswerStatus.DEGRADED:
        parts.append(f"<p><b>{escape(t('ui.conversation.degraded'))}</b></p>")
    else:
        if answer.status is AnswerStatus.UNSUPPORTED:
            parts.append(f"<p><b>{escape(t('ui.conversation.unsupported'))}</b></p>")
        body = escape(answer.text).replace("\n", "<br>")
        parts.append(f"<p>{body}</p>")
        if answer.removed_citations:
            ids = ", ".join(answer.removed_citations)
            parts.append(f"<p><i>{escape(t('ui.conversation.removed', ids=ids))}</i></p>")
    if answer.contradictions:
        parts.append(f"<h3>{escape(t('ui.conversation.contradictions'))}</h3><ul>")
        for item in answer.contradictions:
            claims = "; ".join(f"{c.value.isoformat()} [{c.evidence_id}]" for c in item.claims)
            subject = t("ui.conversation.contradiction", subject=", ".join(item.subject))
            parts.append(f"<li>{escape(subject)} {escape(claims)}</li>")
        parts.append("</ul>")
    parts.append(sources_html(answer.evidence))
    return "".join(parts)


# `outlook: <date> <sender> — <subject> #<short id>` (SPEC §17): the id is for the model.
EMAIL_REFERENCE = re.compile(r"^outlook:\s*(?P<title>.*?)\s*#[0-9a-f]+$")


def sources_html(evidence: tuple[Evidence, ...]) -> str:
    """Files show where and an excerpt; an email shows its date, sender and subject only."""
    parts = [f"<h3>{escape(t('ui.conversation.sources'))}</h3><ol>"]
    for e in evidence:
        email = EMAIL_REFERENCE.match(e.path_ref)
        if email:
            title = t("ui.conversation.email_source", title=email["title"])
            parts.append(f"<li><b>[{e.id}]</b> {escape(title)}</li>")
            continue
        where = t(
            "ui.conversation.source", path=e.path_ref, locator=e.locator, version=e.source_version
        )
        excerpt = escape(" ".join(e.excerpt.split()))
        parts.append(f"<li><b>[{e.id}]</b> {escape(where)}<br><small>{excerpt}</small></li>")
    parts.append("</ol>")
    return "".join(parts)


def outlook_action_text(kind: ActionKind, params: dict[str, Any]) -> str:
    """What will happen in Outlook, with every value the action uses (issue #37)."""
    match kind:
        case ActionKind.MAIL_READ:
            key = "mail_read" if params["read"] else "mail_unread"
            return t(f"ui.proposals.{key}", mail=hide_short_ids(params["mail"]))
        case ActionKind.MAIL_MOVE:
            return t(
                "ui.proposals.mail_move",
                mail=hide_short_ids(params["mail"]),
                folder=params["folder"],
            )
        case ActionKind.MAIL_DRAFT:
            return _draft_text(params)
        case ActionKind.MAIL_SEND:
            return t("ui.proposals.strong_prefix") + _draft_text(params, "send")
        case ActionKind.MAIL_DELETE:
            return t("ui.proposals.strong_prefix") + t(
                "ui.proposals.mail_delete", mail=hide_short_ids(params["mail"])
            )
        case ActionKind.MEETING_INVITE:
            attendees = "; ".join(params["attendees"])
            text = t("ui.proposals.meeting_invite", attendees=attendees) + "\n"
            text += _appointment_text(params, "meeting_when")
            if params["unknown"]:
                text += "\n" + t(
                    "ui.proposals.draft_unknown", addresses="; ".join(params["unknown"])
                )
            return t("ui.proposals.strong_prefix") + text
        case ActionKind.EVENT_DELETE:
            return t("ui.proposals.strong_prefix") + t(
                "ui.proposals.event_delete", event=_event_text(params)
            )
        case ActionKind.MEETING_RESPOND:
            response = t(f"ui.strong.response_{params['response']}")
            return t("ui.proposals.strong_prefix") + t(
                "ui.proposals.meeting_respond", response=response, event=_event_text(params)
            )
        case _:
            return _appointment_text(params)


def _event_text(params: dict[str, Any]) -> str:
    """An event by subject, organiser and time, never by its short id (SPEC §17)."""
    if not params.get("start"):  # card made before W4-33: nothing else is known
        return t("ui.proposals.event_unnamed")
    start = datetime.fromisoformat(params["start"])
    when = t(
        "ui.proposals.event_when", day=_day_text(start.date().isoformat()), time=f"{start:%H:%M}"
    )
    subject = params.get("subject") or t("ui.proposals.event_private")
    organizer = params.get("organizer") or ""
    by = t("ui.proposals.event_organizer", organizer=organizer) if organizer else ""
    return t("ui.proposals.event", subject=subject, when=when, organizer=by)


def _appointment_text(params: dict[str, Any], key: str = "appointment") -> str:
    start = datetime.fromisoformat(params["start"])
    location = params["location"]
    return t(
        f"ui.proposals.{key}",
        title=params["title"],
        day=_day_text(start.date().isoformat()),
        time=f"{start:%H:%M}",
        minutes=params["minutes"],
        location=t("ui.proposals.location", location=location) if location else "",
    )


def _draft_text(params: dict[str, Any], prefix: str = "draft") -> str:
    lines = [t(f"ui.proposals.{prefix}_{params['mode']}", mail=params.get("mail", ""))]
    if params["to"]:
        lines.append(t("ui.proposals.draft_to", addresses="; ".join(params["to"])))
    if params["cc"]:
        lines.append(t("ui.proposals.draft_cc", addresses="; ".join(params["cc"])))
    if params["subject"]:
        lines.append(t("ui.proposals.draft_subject", subject=params["subject"]))
    lines.append(params["body"])
    if params["unknown"]:
        lines.append(t("ui.proposals.draft_unknown", addresses="; ".join(params["unknown"])))
    return "\n".join(lines)


def describe_proposal(
    proposal: Proposal,
    project_of: Callable[[int], Project | None],
    task_of: Callable[[int], Task | None],
    *,
    with_version: bool = True,
) -> str:
    """Readable sentence for a proposal (R3: the user confirms what they read)."""
    params = proposal.action.params
    number = target_id(proposal.target) or 0
    project = project_of(number) if proposal.target.startswith("project:") else None
    project_title = project.title if project else proposal.target
    if proposal.target == NEW_PROJECT and "project" in params:
        project_title = t("ui.proposals.new_project", title=params["project"])
    match proposal.action.kind:
        case ActionKind.CREATE_PROJECT:
            text = t("ui.proposals.create_project", title=params["title"])
        case ActionKind.SET_PROJECT_STATUS:
            text = t(
                "ui.proposals.set_project_status",
                project=project_title,
                status=status_label(params["status"]),
            )
        case ActionKind.ADD_TASK:
            due = (
                t("ui.proposals.due_suffix", due=_day_text(params["due"]))
                if params.get("due")
                else ""
            )
            text = t("ui.proposals.add_task", project=project_title, title=params["title"], due=due)
        case ActionKind.SET_TASK:
            task = task_of(number)
            changes = ", ".join(
                t("ui.proposals.change", field=t(f"field.{k}"), value=_value(k, v))
                for k, v in sorted(params.items())
            )
            text = t(
                "ui.proposals.set_task",
                task=task.title if task else proposal.target,
                changes=changes,
            )
        case (
            ActionKind.MAIL_READ
            | ActionKind.MAIL_MOVE
            | ActionKind.MAIL_DRAFT
            | ActionKind.APPOINTMENT
            | ActionKind.MAIL_SEND
            | ActionKind.MAIL_DELETE
            | ActionKind.MEETING_INVITE
            | ActionKind.MEETING_RESPOND
            | ActionKind.EVENT_DELETE
        ):
            return outlook_action_text(proposal.action.kind, params)  # its version is a time
    if not with_version:
        return text
    return text + t("ui.proposals.version", version=proposal.target_version)


def _day_text(value: object) -> str:
    """ISO date shown in the user's format; anything else as is."""
    try:
        return day(date.fromisoformat(str(value)))
    except ValueError:
        return str(value)


def _value(field: str, value: object) -> str:
    if field == "status":
        return status_label(str(value))
    if field == "due" and value:
        return _day_text(value)
    return str(value) if value else t("status.none")


def message_time(moment: datetime, now: datetime) -> str:
    """Time only for a message of the day, full date and time for an older one."""
    if moment.date() == now.date():
        return moment.strftime("%H:%M")
    return f"{day(moment.date())} {moment.strftime('%H:%M')}"


def day(value: date) -> str:
    return value.strftime(t("ui.date_format"))


def _paragraph(text: str) -> str:
    return f"<p>{escape(text)}</p>"


def event_line(event: CalendarEvent) -> str:
    """ "09:00–10:00 Subject (place)"; private events show their times only."""
    hours = f"{event.start:%H:%M}–{event.end:%H:%M}"
    when = t("ui.brief.all_day") if event.all_day else hours
    subject = t("ui.brief.private_event") if event.private else event.subject or "-"
    place = f" ({event.location})" if event.location else ""
    kind = "" if event.kind is TimeKind.MEETING else t(f"ui.brief.kind_{event.kind.value}")
    sender = t("ui.brief.invited_by", name=event.organizer) if event.organizer else ""
    return f"{when} {subject}{place}{sender}{kind}"


def _events_html(workload: Workload) -> str:
    if workload.calendar_unavailable:
        return _paragraph(t("ui.brief.calendar_unavailable"))
    meetings = _paragraph(meetings_line(workload.days[0])) if workload.days else ""
    if not workload.events:
        return meetings
    items = "".join(f"<li>{escape(event_line(e))}</li>" for e in workload.events)
    title = escape(t("ui.brief.events", count=len(workload.events)))
    return f"<p>{title}</p><ul>{items}</ul>{meetings}"


def _slots(slots: tuple[tuple[datetime, datetime], ...]) -> str:
    return ", ".join(f"{b:%H:%M}–{e:%H:%M}" for b, e in slots[:FREE_SLOTS_SHOWN])


def meetings_line(load: DayLoad) -> str:
    """Today's meeting time, the free slots left, focus blocks and time away (SPEC §14)."""
    if load.off:
        return t("ui.brief.day_off")
    slots = _slots(load.free_slots)
    parts = [
        t(
            "ui.brief.meetings",
            busy=duration(load.busy_minutes),
            free=duration(load.free_minutes),
            slots=f" ({slots})" if slots else "",
        )
    ]
    if load.focus_slots:
        focus = duration(load.focus_minutes)
        parts.append(t("ui.brief.focus", focus=focus, slots=_slots(load.focus_slots)))
    if load.away_minutes:
        parts.append(t("ui.brief.away", time=duration(load.away_minutes)))
    if load.personal_minutes:
        parts.append(t("ui.brief.personal", time=duration(load.personal_minutes)))
    return " ".join(parts)


def focus_suggestion(ritual: Ritual) -> str:
    """Morning plan: the next focus block suits the first priority."""
    days = ritual.workload.days
    if not ritual.focus or not days or not days[0].focus_slots:
        return ""
    begin, end = days[0].focus_slots[0]
    title = ritual.focus[0].item.task.title
    return t("ui.ritual.focus_slot", slot=f"{begin:%H:%M}–{end:%H:%M}", title=title)


def reason_text(reason: Reason) -> str:
    return t(reason.key, None, **reason.params)


def load_html(workload: Workload) -> str:
    """High load or overload, in bold, with the reasons; nothing when the load is normal."""
    load = workload.load
    if load.level is LoadLevel.NORMAL:
        return ""
    key = "ui.brief.overloaded" if load.level is LoadLevel.OVERLOAD else "ui.brief.high"
    reasons = "".join(f"<li>{escape(reason_text(r))}</li>" for r in load.reasons)
    return f"<p><b>{escape(t(key))}</b></p><ul>{reasons}</ul>"


def priority_line(priority: Priority) -> str:
    when = t("ui.brief.due", day=day(priority.due)) if priority.due else ""
    urgency = t(f"ui.brief.urgency_{priority.urgency.name.lower()}")
    return t(
        "ui.brief.item",
        title=priority.item.task.title,
        project=priority.item.project,
        urgency=urgency,
        due=when,
    )


def _task_line(item: TaskItem) -> str:
    return t("ui.ritual.task", title=item.task.title, project=item.project)


def _stuck_line(item: TaskItem) -> str:
    since = date.fromisoformat(item.task.changed) if item.task.changed else None
    when = day(since) if since else "?"
    return t("ui.ritual.stuck_item", title=item.task.title, project=item.project, since=when)


def _section(title: str, lines: list[str], ordered: bool = False) -> str:
    if not lines:
        return ""
    tag = "ol" if ordered else "ul"
    items = "".join(f"<li>{escape(line)}</li>" for line in lines)
    return f"<p>{escape(title)}</p><{tag}>{items}</{tag}>"


def ritual_html(ritual: Ritual, advice: str = "") -> str:
    """Morning plan, evening review or weekly review (SPEC §14)."""
    workload = ritual.workload
    title = t(f"ui.ritual.{ritual.kind.value}_title", day=day(workload.today))
    parts = [f"<h3>{escape(title)}</h3>"]
    match ritual.kind:
        case RitualKind.MORNING:
            parts.append(_events_html(workload))
            if not workload.open_tasks:
                parts.append(_paragraph(t("ui.brief.empty")))
            parts.append(load_html(workload))
            if ritual.energy is not None:
                parts.append(_paragraph(t(f"ui.ritual.energy_{ritual.energy.value}")))
            focus = [priority_line(p) for p in ritual.focus]
            parts.append(_section(t("ui.ritual.focus"), focus, ordered=True))
            suggestion = focus_suggestion(ritual)
            if suggestion:
                parts.append(_paragraph(suggestion))
        case RitualKind.EVENING:
            parts.append(_paragraph(t("ui.ritual.done_today", count=len(ritual.done))))
            parts.append(_section(t("ui.ritual.done_list"), [_task_line(i) for i in ritual.done]))
            carry = [priority_line(p) for p in ritual.carry_over]
            parts.append(_section(t("ui.ritual.carry_over"), carry))
            if not carry:
                parts.append(_paragraph(t("ui.ritual.nothing_left")))
        case RitualKind.WEEKLY:
            counts = t(
                "ui.ritual.week_counts",
                done=len(ritual.done),
                open=workload.open_tasks,
                overdue=workload.overdue,
            )
            parts.append(_paragraph(counts))
            parts.append(load_html(workload))
            coming = [priority_line(p) for p in ritual.coming]
            parts.append(_section(t("ui.ritual.coming"), coming))
    parts.append(_section(t("ui.ritual.stuck"), [_stuck_line(i) for i in ritual.stuck]))
    if ritual.ask_energy:
        parts.append(_paragraph(t("ui.ritual.ask_energy")))
    if advice:
        body = escape(advice).replace("\n", "<br>")
        parts.append(f"<p><i>{escape(t('ui.brief.advice'))}</i> {body}</p>")
    return "".join(p for p in parts if p)


def brief_html(workload: Workload, advice: str = "") -> str:
    """Daily brief: events, counts, overload alert, first priorities, optional advice."""
    parts = [f"<h3>{escape(t('ui.brief.title', day=day(workload.today)))}</h3>"]
    parts.append(_events_html(workload))
    if not workload.open_tasks:
        parts.append(_paragraph(t("ui.brief.empty")))
    else:
        counts = t(
            "ui.brief.counts",
            open=workload.open_tasks,
            overdue=workload.overdue,
            today=workload.due_today,
            soon=workload.due_soon,
        )
        parts.append(_paragraph(counts))
        parts.append(load_html(workload))
        parts.append(f"<p>{escape(t('ui.brief.priorities'))}</p><ol>")
        parts += [f"<li>{escape(priority_line(p))}</li>" for p in workload.priorities[:BRIEF_TASKS]]
        parts.append("</ol>")
    if workload.pending_proposals:
        parts.append(_paragraph(t("ui.brief.pending", count=workload.pending_proposals)))
    if advice:
        body = escape(advice).replace("\n", "<br>")
        parts.append(f"<p><i>{escape(t('ui.brief.advice'))}</i> {body}</p>")
    return "".join(parts)


def reply_html(reply: Reply) -> str:
    """Assistant bubble for a reply; proposal cards are separate widgets."""
    match reply.kind:
        case ReplyKind.TEXT | ReplyKind.REFUSED:
            return "".join(_paragraph(line) for line in t(reply.text).split("\n"))
        case ReplyKind.ANSWER:
            assert reply.answer is not None
            return answer_html(reply.answer)
        case ReplyKind.NOTE_SAVED:
            assert reply.note is not None
            return _paragraph(t("ui.chat.note_saved", id=reply.note.id))
        case ReplyKind.PROPOSALS:
            parts: list[str] = []
            if reply.proposals or not (reply.notes or reply.worries):
                parts.append(_paragraph(t("ui.chat.proposals", count=len(reply.proposals))))
            if reply.notes:
                parts.append(_paragraph(t("ui.chat.dump_notes", count=len(reply.notes))))
            parts.append(_section(t("ui.chat.worries"), list(reply.worries)))
            return "".join(parts)
        case ReplyKind.BRIEF:
            assert reply.workload is not None
            return brief_html(reply.workload, reply.text)
        case ReplyKind.RITUAL:
            assert reply.ritual is not None
            return ritual_html(reply.ritual, reply.text)


# Short ids of emails and events (`#ab12cd34`, SPEC §17) are for the tools only: the
# model is told not to show them, and the display removes those it shows anyway.
SHORT_ID = re.compile(r"\s*\(\s*#[0-9a-f]{8}\s*\)|\s*(?<![\w&])#[0-9a-f]{8}(?!\w)")


def hide_short_ids(text: str) -> str:
    return SHORT_ID.sub("", text)


def model_text_html(text: str) -> str:
    """Model text without short ids, escaped first, then light markdown: `#` headings,
    **bold**, *italic*, `code`, /commands, bullet and numbered lists."""
    text = hide_short_ids(text)
    parts: list[str] = []
    items: list[str] = []
    list_tag = ""
    for line in text.split("\n"):
        stripped = line.strip()
        tag, item = _list_item(stripped)
        if tag and tag != list_tag and items:
            parts.append(f"<{list_tag}>{''.join(items)}</{list_tag}>")
            items = []
        if tag:
            list_tag = tag
            items.append(f"<li>{_inline(item)}</li>")
            continue
        if items:
            parts.append(f"<{list_tag}>{''.join(items)}</{list_tag}>")
            items = []
        if heading := HEADING.match(stripped):
            parts.append(f"<h3>{_inline(heading.group(1))}</h3>")
        elif stripped:
            parts.append(f"<p>{_inline(stripped)}</p>")
    if items:
        parts.append(f"<{list_tag}>{''.join(items)}</{list_tag}>")
    return "".join(parts)


BULLET_MARKERS = ("- ", "* ", "• ")
NUMBERED = re.compile(r"^\d{1,3}[.)]\s+(.*)$")
HEADING = re.compile(r"^#{1,4}\s+(.+)$")
# A single star pair hugging non-blank text, not part of a word or of a "**" marker.
ITALIC = re.compile(r"(?<![*\w])\*(?=[^\s*])([^*]*?[^\s*])\*(?![*\w])")
CODE = re.compile(r"`([^`]+)`")
# A chat command: a slash starting a word, not inside a date, a path or an address.
COMMAND = re.compile(r"(?<![\w/&;<])(/[a-zA-Zà-ÿ]+)")


def _list_item(line: str) -> tuple[str, str]:
    if line.startswith(BULLET_MARKERS):
        return "ul", line[2:].strip()
    if numbered := NUMBERED.match(line):
        return "ol", numbered.group(1)
    return "", ""


def _inline(text: str) -> str:
    pieces = CODE.split(escape(text))  # odd pieces are code, left as typed
    return "".join(
        f"<code>{piece}</code>" if index % 2 else _styled(piece)
        for index, piece in enumerate(pieces)
    )


def _styled(html: str) -> str:
    html = ITALIC.sub(r"<i>\1</i>", _bold(html))
    return COMMAND.sub(r"<code>\1</code>", html)


CODE_FONT = "Atkinson Hyperlegible Mono"  # bundled with the app (ui/assets/fonts)


@dataclass(frozen=True)
class Theme:
    """Theme colours used inside messages (Qt rich text has no style sheet classes)."""

    accent: str = "#3f6b5a"
    code_background: str = "#e2ded4"
    muted: str = "#7d8782"  # message times


def themed_html(html: str, theme: Theme) -> str:
    """Colour headings and code with the theme; the rest keeps the text colour."""
    return html.replace(
        "<h3>", f'<h3 style="color: {theme.accent}; margin-top: 4px; margin-bottom: 4px">'
    ).replace(
        "<code>",
        f'<code style="color: {theme.accent}; background-color: {theme.code_background}; '
        f"font-family: '{CODE_FONT}'\">",
    )


def _bold(html: str) -> str:
    pieces = html.split("**")
    if len(pieces) < 3:
        return html
    if len(pieces) % 2 == 0:  # unbalanced: keep the last marker as text
        pieces[-2:] = ["**".join(pieces[-2:])]
    return "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(pieces))


def dimension_label(dimension: Dimension) -> str:
    return t(f"personality.dimension.{dimension.value}")


def level_label(dimension: Dimension, value: str | int) -> str:
    if dimension is Dimension.HUMOUR:
        return f"{value}/5"
    return t(f"personality.level.{dimension.value}.{value}")


def profile_html(profile: PersonalityProfile) -> str:
    """The twelve dimensions as a table (SPEC §15)."""
    rows = "".join(
        f"<tr><td>{escape(dimension_label(d))}&nbsp;&nbsp;</td>"
        f"<td><b>{escape(level_label(d, profile.value(d)))}</b></td></tr>"
        for d in Dimension
    )
    off = "" if profile.enabled else f"<p><i>{escape(t('commands.off_state'))}</i></p>"
    return f"{off}<table>{rows}</table>"


def history_html(history: tuple[PersonalityVersion, ...]) -> str:
    items = "".join(
        "<li>"
        + escape(
            t(
                "commands.history_item",
                date=version.created_at[:16].replace("T", " "),
                source=t(f"commands.sources.{version.source}"),
            )
        )
        + "</li>"
        for version in history
    )
    return f"<ol>{items}</ol>"


def agent_reply_html(reply: AgentReply) -> str:
    """Assistant bubble for an agent reply; cards are separate widgets."""
    parts: list[str] = []
    if reply.notice:
        parts.append(f"<p><i>{escape(t(reply.notice))}</i></p>")
    if reply.legacy is not None:
        parts.append(reply_html(reply.legacy))
    if reply.local:
        parts.append(model_text_html(t(reply.local).format(**reply.params)))
    if reply.text:
        parts.append(model_text_html(reply.text))
        if reply.removed:
            ids = ", ".join(reply.removed)
            parts.append(f"<p><i>{escape(t('agent.removed', ids=ids))}</i></p>")
        if reply.sources:
            parts.append(sources_html(reply.sources))
        if reply.no_card:
            parts.append(f"<p><b>{escape(t('agent.no_card'))}</b></p>")
    if reply.profile is not None:
        parts.append(profile_html(reply.profile))
    if reply.history:
        parts.append(history_html(reply.history))
    if reply.facts:
        items = "".join(
            f"<li>{escape(t('commands.memory_item', id=f.id, text=f.text))}</li>"
            for f in reply.facts
        )
        parts.append(f"<ul>{items}</ul>")
    elif reply.local == "commands.memory":
        parts.append(_paragraph(t("commands.memory_empty")))
    if reply.tame is not None:
        parts.append(tk_html(reply.tame))
    return "".join(parts)


def tk_html(result: TkResult) -> str:
    """The typed command, then what tk printed as is (monospace), then how it ended."""
    parts = [f"<p><code>{escape(result.command)}</code></p>"]
    if result.output.text:
        parts.append(
            f"<pre style=\"font-family: '{CODE_FONT}'\">{escape(result.output.text)}</pre>"
        )
    if result.output.timed_out:
        parts.append(_paragraph(t("commands.tk_timeout")))
    elif result.output.exit_code is None:
        parts.append(_paragraph(t("ui.conversation.cancelled")))
    elif result.asked:
        parts.append(_paragraph(t("commands.tk_asked")))
    elif result.output.exit_code != 0:
        parts.append(_paragraph(t("commands.tk_exit", code=result.output.exit_code)))
    elif not result.output.text:
        parts.append(_paragraph(t("commands.tk_silent")))
    return "".join(parts)


def describe_card(
    card: Card,
    project_of: Callable[[int], Project | None],
    task_of: Callable[[int], Task | None],
) -> str:
    """Plain text of a card: the person confirms what they read (R3)."""
    match card.kind:
        case CardKind.PROPOSAL:
            assert card.proposal is not None
            return describe_proposal(card.proposal, project_of, task_of, with_version=False)
        case CardKind.NOTE:
            return t("agent.card.note", text=card.text)
        case CardKind.MEMORY:
            return t("agent.card.memory", text=card.text)
        case CardKind.PERSONALITY:
            assert card.dimension is not None and card.value is not None
            text = t(
                "agent.card.personality",
                dimension=dimension_label(card.dimension),
                value=level_label(card.dimension, card.value),
            )
            return t("agent.card.style", change=text, reason=card.text) if card.text else text
        case CardKind.FORGET:
            return t("agent.card.forget")
        case CardKind.TAME:
            return t("agent.card.tame", command=card.text)
