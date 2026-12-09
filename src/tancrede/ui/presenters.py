"""Text shown to the user, built from domain objects (no source or database access)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from html import escape

from tancrede.domain.evidence import Answer, AnswerStatus
from tancrede.domain.projects import Project, Task
from tancrede.domain.proposals import NEW_PROJECT, ActionKind, Proposal, target_id
from tancrede.domain.workload import Workload
from tancrede.i18n import t
from tancrede.services.assistant_service import Reply, ReplyKind

BRIEF_TASKS = 7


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
    parts.append(f"<h3>{escape(t('ui.conversation.sources'))}</h3><ol>")
    for e in answer.evidence:
        where = t(
            "ui.conversation.source", path=e.path_ref, locator=e.locator, version=e.source_version
        )
        excerpt = escape(" ".join(e.excerpt.split()))
        parts.append(f"<li><b>[{e.id}]</b> {escape(where)}<br><small>{excerpt}</small></li>")
    parts.append("</ol>")
    return "".join(parts)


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


def day(value: date) -> str:
    return value.strftime(t("ui.date_format"))


def _paragraph(text: str) -> str:
    return f"<p>{escape(text)}</p>"


def brief_html(workload: Workload, advice: str = "") -> str:
    """Daily brief: counts, overload alert, first priorities, optional model advice."""
    parts = [f"<p><b>{escape(t('ui.brief.title', day=day(workload.today)))}</b></p>"]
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
        if workload.overloaded:
            parts.append(f"<p><b>{escape(t('ui.brief.overloaded'))}</b></p>")
        parts.append(f"<p>{escape(t('ui.brief.priorities'))}</p><ol>")
        for priority in workload.priorities[:BRIEF_TASKS]:
            when = t("ui.brief.due", day=day(priority.due)) if priority.due else ""
            urgency = t(f"ui.brief.urgency_{priority.urgency.name.lower()}")
            item = t(
                "ui.brief.item",
                title=priority.item.task.title,
                project=priority.item.project,
                urgency=urgency,
                due=when,
            )
            parts.append(f"<li>{escape(item)}</li>")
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
            return _paragraph(t("ui.chat.proposals", count=len(reply.proposals)))
        case ReplyKind.BRIEF:
            assert reply.workload is not None
            return brief_html(reply.workload, reply.text)
