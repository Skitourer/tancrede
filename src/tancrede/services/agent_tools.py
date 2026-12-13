"""Tools the agent may ask for (SPEC §14): read tools run at once, propose tools only
describe a change that becomes a card (R6, T-AGENT-01).

Arguments come from the model: they are checked here (names, types, required) and
anything unexpected is dropped (T-AGENT-03). Every result goes through the
classification filter before it reaches the model (T-AGENT-02).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from enum import StrEnum
from typing import Any

from tancrede.domain.calendar import CalendarEvent, TimeKind
from tancrede.domain.day_load import DayLoad, duration
from tancrede.domain.errors import SourceUnavailable, TaskStoreError
from tancrede.domain.evidence import Evidence
from tancrede.domain.projects import ProjectStatus, TaskStatus
from tancrede.domain.proposals import ActionKind
from tancrede.domain.workload import Workload
from tancrede.services.evidence_service import build_evidence
from tancrede.services.project_service import ProjectService
from tancrede.services.search_service import SearchService

MAX_EXCERPT_CHARS = 600
MAX_LISTED = 40
MAX_EVENT_DAYS = 31
DEFAULT_EVENT_DAYS = 7
MAX_EMAIL_DAYS = 90  # the default `outlook.mail_days` window (SPEC §17)
DEFAULT_EMAIL_DAYS = 7


class ToolKind(StrEnum):
    READ = "read"
    PROPOSE = "propose"


@dataclass(frozen=True)
class Tool:
    name: str
    kind: ToolKind
    description: str
    required: Mapping[str, type] = field(default_factory=dict[str, type])
    optional: Mapping[str, type] = field(default_factory=dict[str, type])

    def signature(self) -> str:
        args = [f"{n}: {t.__name__}" for n, t in self.required.items()]
        args += [f"{n}?: {t.__name__}" for n, t in self.optional.items()]
        return f"{self.name}({', '.join(args)}) — {self.description}"


TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool(
            "search_sources",
            ToolKind.READ,
            "search the person's documents, notes and emails; returns excerpts [E1]… to cite",
            {"query": str},
        ),
        Tool(
            "list_tasks",
            ToolKind.READ,
            "open tasks (status: todo, in_progress, done or all)",
            optional={"project": str, "status": str},
        ),
        Tool("list_projects", ToolKind.READ, "projects with their status"),
        Tool("get_workload", ToolKind.READ, "today's priorities and overload, computed by the app"),
        Tool(
            "list_events",
            ToolKind.READ,
            "calendar events read from Outlook, from start (YYYY-MM-DD, default today; for"
            " tomorrow give tomorrow's date) over days (1 to 31, default 7); the first line"
            " gives the days covered; an event's #id is only for propose_meeting_response and"
            " propose_delete_event, never shown to the person",
            optional={"start": str, "days": int},
        ),
        Tool(
            "list_emails",
            ToolKind.READ,
            "emails received from today back (days: 1 to 90, default 7), newest first, as read"
            " from Outlook at most 5 minutes ago: date, sender, subject, #id, then read or"
            " unread; read one with search_sources; the #id is only for the propose_* tools,"
            " never shown to the person",
            optional={"days": int},
        ),
        Tool(
            "propose_task",
            ToolKind.PROPOSE,
            "card to add a task (due: YYYY-MM-DD; project created on confirmation if new)",
            {"title": str},
            {"project": str, "due": str},
        ),
        Tool(
            "propose_task_update",
            ToolKind.PROPOSE,
            "card to change a task (status: todo, in_progress, done)",
            {"task_id": int},
            {"title": str, "status": str, "due": str},
        ),
        Tool("propose_project", ToolKind.PROPOSE, "card to create a project", {"title": str}),
        Tool(
            "propose_project_status",
            ToolKind.PROPOSE,
            "card to change a project status (active, paused, done)",
            {"project_id": int, "status": str},
        ),
        Tool("propose_note", ToolKind.PROPOSE, "card to save a note", {"text": str}),
        Tool(
            "propose_memory",
            ToolKind.PROPOSE,
            "card to remember a lasting fact about the person (role, preference, habit),"
            " only when they ask you to remember it or clearly agree",
            {"text": str},
        ),
        Tool(
            "propose_personality",
            ToolKind.PROPOSE,
            "card to change one personality dimension (see the style settings)",
            {"dimension": str, "value": str},
        ),
        Tool(
            "propose_mail_read",
            ToolKind.PROPOSE,
            "card to mark an email read or unread; mail = its source name or #id",
            {"mail": str, "state": str},
        ),
        Tool(
            "propose_mail_move",
            ToolKind.PROPOSE,
            "card to move an email to an Outlook folder (never Deleted Items)",
            {"mail": str, "folder": str},
        ),
        Tool(
            "propose_draft",
            ToolKind.PROPOSE,
            "card to save a draft in Outlook, never sent; mode new|reply|reply_all|forward, "
            "mail = the email answered or forwarded, to/cc = addresses separated by ;",
            {"body": str},
            {"mode": str, "mail": str, "to": str, "cc": str, "subject": str},
        ),
        Tool(
            "propose_appointment",
            ToolKind.PROPOSE,
            "card to add a personal appointment without attendees; start = YYYY-MM-DDTHH:MM",
            {"title": str, "start": str},
            {"minutes": int, "location": str},
        ),
        Tool(
            "propose_send",
            ToolKind.PROPOSE,
            "card to send an email; the person checks the exact email in a strong"
            " confirmation, nothing leaves before; same arguments as propose_draft; to send a"
            " draft saved by a card, repeat that card's arguments exactly",
            {"body": str},
            {"mode": str, "mail": str, "to": str, "cc": str, "subject": str},
        ),
        Tool(
            "propose_delete",
            ToolKind.PROPOSE,
            "card to move an email to Deleted Items (strong confirmation, never final)",
            {"mail": str},
        ),
        Tool(
            "propose_meeting",
            ToolKind.PROPOSE,
            "card to send a meeting invitation (strong confirmation); start ="
            " YYYY-MM-DDTHH:MM, attendees = addresses separated by ;",
            {"title": str, "start": str, "attendees": str},
            {"minutes": int, "location": str, "body": str},
        ),
        Tool(
            "propose_meeting_response",
            ToolKind.PROPOSE,
            "card to answer an invitation received (strong confirmation); event = its"
            " #id from list_events, response = accept|tentative|decline",
            {"event": str, "response": str},
        ),
        Tool(
            "propose_delete_event",
            ToolKind.PROPOSE,
            "card to delete a calendar event (strong confirmation); event = its #id from"
            " list_events; an appointment goes to Deleted Items, a meeting the person"
            " organises is cancelled for its attendees, an invitation received is declined;"
            " occurrences of a recurring series are refused",
            {"event": str},
        ),
        Tool(
            "propose_style",
            ToolKind.PROPOSE,
            "card with a style hypothesis drawn from the person's own messages",
            {"dimension": str, "value": str, "reason": str},
        ),
    )
}


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


def _coerce(value: object, expected: type) -> object | None:
    if expected is int:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
        return None
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        text = str(value).strip()
        return text or None
    return None


CALENDAR_TOOLS = frozenset({"list_events"})
EMAIL_TOOLS = frozenset({"list_emails"})
STYLE_TOOLS = frozenset({"propose_style"})
# Outlook action tools, offered only for the actions enabled in `outlook.actions` (#37).
MAIL_TOOLS: dict[str, ActionKind] = {
    "propose_mail_read": ActionKind.MAIL_READ,
    "propose_mail_move": ActionKind.MAIL_MOVE,
    "propose_draft": ActionKind.MAIL_DRAFT,
    "propose_appointment": ActionKind.APPOINTMENT,
    "propose_send": ActionKind.MAIL_SEND,
    "propose_delete": ActionKind.MAIL_DELETE,
    "propose_meeting": ActionKind.MEETING_INVITE,
    "propose_meeting_response": ActionKind.MEETING_RESPOND,
    "propose_delete_event": ActionKind.EVENT_DELETE,
}


def available_tools(
    *,
    calendar: bool,
    emails: bool = False,
    style: bool = False,
    mail: frozenset[ActionKind] = frozenset(),
) -> dict[str, Tool]:
    """Tools offered to the model: calendar and email lists only when Outlook is connected,
    style hypotheses only after consent (T-STYLE-01), Outlook actions only when enabled
    (#37); a call to a tool not offered is dropped."""
    hidden = {name for name, kind in MAIL_TOOLS.items() if kind not in mail}
    if not calendar:
        hidden |= CALENDAR_TOOLS
    if not emails:
        hidden |= EMAIL_TOOLS
    if not style:
        hidden |= STYLE_TOOLS
    return {name: tool for name, tool in TOOLS.items() if name not in hidden}


def check_call(raw: object, tools: Mapping[str, Tool] = TOOLS) -> ToolCall | None:
    """A valid call to an offered tool, with only its declared arguments; None otherwise."""
    if not isinstance(raw, dict):
        return None
    item: dict[str, Any] = {str(k): v for k, v in raw.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    tool = tools.get(str(item.get("name", "")))
    given = item.get("args")
    args_in: dict[str, Any] = (
        {str(k): v for k, v in given.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        if isinstance(given, dict)
        else {}
    )
    if tool is None:
        return None
    args: dict[str, Any] = {}
    for name, expected in tool.required.items():
        value = _coerce(args_in.get(name), expected)
        if value is None:
            return None
        args[name] = value
    for name, expected in tool.optional.items():
        if name in args_in and (value := _coerce(args_in[name], expected)) is not None:
            args[name] = value
    return ToolCall(tool.name, args)


class ReadTools:
    """Read tools; `allowed` is the classification check (False = excluded label)."""

    def __init__(
        self,
        search: SearchService,
        projects: ProjectService,
        workload: Callable[[], Workload],
        allowed: Callable[[str], bool],
        events: Callable[[date, int], list[CalendarEvent]] | None = None,
        emails: Callable[[int], list[str]] | None = None,
        *,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._search = search
        self._projects = projects
        self._workload = workload
        self._allowed = allowed
        self._events = events  # (first day, day count); None: no calendar connected
        self._today = today
        self._emails = emails  # source names of indexed emails; None: no mailbox connected
        self.evidence: list[Evidence] = []  # every excerpt shown to the model in this turn

    def run(self, call: ToolCall) -> str:
        try:
            return self._run(call)
        except TaskStoreError:  # TAME missing or failing: the model is told, nothing breaks
            return "task list unavailable"
        except SourceUnavailable:  # Outlook closed or failing: same
            return "calendar unavailable"

    def _run(self, call: ToolCall) -> str:
        match call.name:
            case "search_sources":
                return self._search_sources(str(call.args["query"]))
            case "list_tasks":
                return self._list_tasks(call.args.get("project"), call.args.get("status"))
            case "list_projects":
                return self._list_projects()
            case "get_workload":
                return self._get_workload()
            case "list_events":
                return self._list_events(call.args.get("start"), call.args.get("days"))
            case "list_emails":
                return self._list_emails(call.args.get("days"))
            case _:
                return "unknown tool"

    def _keep(self, lines: list[str]) -> str:
        kept = [line for line in lines if self._allowed(line)]
        return "\n".join(kept[:MAX_LISTED]) or "nothing"

    def _search_sources(self, query: str) -> str:
        found: list[str] = []
        for item in build_evidence(self._search.search(query)):
            if not self._allowed(item.excerpt):
                continue
            numbered = replace(item, id=f"E{len(self.evidence) + 1}")
            self.evidence.append(numbered)
            excerpt = " ".join(numbered.excerpt.split())[:MAX_EXCERPT_CHARS]
            found.append(f"[{numbered.id}] ({numbered.source_name}, {numbered.locator}) {excerpt}")
        return "\n".join(found) or "nothing found"

    def _list_tasks(self, project: object, status: object) -> str:
        wanted = str(status or "open")
        lines: list[str] = []
        for item in self._projects.projects():
            if project and str(project).casefold() not in item.title.casefold():
                continue
            for task in self._projects.tasks(item.id):
                is_open = task.status is not TaskStatus.DONE
                if wanted == "open" and not is_open:
                    continue
                if wanted in {s.value for s in TaskStatus} and task.status.value != wanted:
                    continue
                lines.append(
                    f"task {task.id} | {task.title} | project {item.id} {item.title}"
                    f" | {task.status.value} | due {task.due or '-'}"
                )
        return self._keep(lines)

    def _list_projects(self) -> str:
        return self._keep(
            [f"project {p.id} | {p.title} | {p.status.value}" for p in self._projects.projects()]
        )

    def _get_workload(self) -> str:
        workload = self._workload()
        head = (
            f"today {workload.today.isoformat()}; open {workload.open_tasks}; overdue"
            f" {workload.overdue}; due today {workload.due_today}; due within 7 days"
            f" {workload.due_soon}; load {workload.load.level.name.lower()};"
            f" pending proposals {workload.pending_proposals}"
        )
        lines = [
            f"{n}. task {p.item.task.id} | {p.item.task.title} | {p.item.project} |"
            f" {p.urgency.name.lower()} | due {p.due.isoformat() if p.due else '-'}"
            for n, p in enumerate(workload.priorities, start=1)
        ]
        if workload.calendar_unavailable:
            head += "; calendar unavailable"
        lines += [event_line(e) for e in workload.events]
        head += "".join(f"\n{day_line(d)}" for d in workload.days)
        return head + "\n" + self._keep(lines)

    def _list_events(self, start: object, days: object) -> str:
        if self._events is None:
            return "no calendar connected"
        try:
            first = date.fromisoformat(str(start)) if start is not None else self._today()
        except ValueError:
            return "invalid start, give a date as YYYY-MM-DD"
        count = max(1, min(days if isinstance(days, int) else DEFAULT_EVENT_DAYS, MAX_EVENT_DAYS))
        # The covered days are stated so that "nothing tomorrow" cannot be read from a
        # list of today's events.
        period = f"{_day(first)} to {_day(first + timedelta(days=count - 1))}"
        lines = [
            line for line in map(event_line, self._events(first, count)) if self._allowed(line)
        ]
        if not lines:
            return f"no event from {period}"
        return "\n".join([f"events from {period}:", *lines[:MAX_LISTED]])

    def _list_emails(self, days: object) -> str:
        if self._emails is None:
            return "no mailbox connected"
        count = days if isinstance(days, int) else DEFAULT_EMAIL_DAYS
        names = self._emails(max(1, min(count, MAX_EMAIL_DAYS)))
        if not names:
            return "no email received in these days, or Outlook is not answering"
        return self._keep([f"email {name}" for name in names])


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _day(day: date) -> str:
    """English weekday whatever the system locale (`%A` follows it)."""
    return f"{WEEKDAYS[day.weekday()]} {day.isoformat()}"


def event_line(event: CalendarEvent) -> str:
    """One event for the model; private events carry their times only."""
    if event.all_day:
        when = f"{event.start:%Y-%m-%d} all day"
    else:
        when = f"{event.start:%Y-%m-%d %H:%M}-{event.end:%H:%M}"
    subject = "private event" if event.private else event.subject or "-"
    place = f" | {event.location}" if event.location else ""
    invitation = ""
    if event.invitation:
        sender = f" from {event.organizer}" if event.organizer else ""
        invitation = f" | invitation{sender}"
    reference = f" #{event.ref}" if event.ref else ""  # to answer or delete it
    kind = "" if event.kind is TimeKind.MEETING else f" | {KIND_NOTES[event.kind]}"
    return f"event {when} | {subject}{place}{invitation}{kind}{reference}"


KIND_NOTES = {
    TimeKind.FOCUS: "focus block: free time to work, not a meeting",
    TimeKind.AWAY: "leave or travel: not working",
    TimeKind.PERSONAL: "personal time: not working",
    TimeKind.FREE: "shown as free",
}


PROJECT_STATUSES = frozenset(s.value for s in ProjectStatus)


def day_line(load: DayLoad) -> str:
    """Meeting time of one working day for the model: times only, never subjects."""
    head = f"{load.day.isoformat()} {load.day:%a}:"
    if load.off:
        return f"{head} not working (leave, travel or personal time)"
    slots = ", ".join(f"{b:%H:%M}-{e:%H:%M}" for b, e in load.free_slots) or "none"
    line = (
        f"{head} meetings {duration(load.busy_minutes)}"
        f" ({load.share:.0%} of the working day), free {duration(load.free_minutes)}: {slots}"
    )
    if load.focus_slots:
        focus = ", ".join(f"{b:%H:%M}-{e:%H:%M}" for b, e in load.focus_slots)
        line += f"; focus blocks {focus}"
    if load.away_minutes or load.personal_minutes:
        line += f"; not working {duration(load.away_minutes + load.personal_minutes)}"
    return line
