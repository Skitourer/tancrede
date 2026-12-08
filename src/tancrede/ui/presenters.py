"""Text shown to the user, built from domain objects (no source or database access)."""

from __future__ import annotations

from collections.abc import Callable
from html import escape

from tancrede.domain.evidence import Answer, AnswerStatus
from tancrede.domain.projects import Project, Task
from tancrede.domain.proposals import ActionKind, Proposal, target_id
from tancrede.i18n import t


def status_label(value: str | None) -> str:
    return t(f"status.{value}") if value else t("status.none")


def answer_html(answer: Answer) -> str:
    """Answer, contradictions and sources; every piece of text is escaped."""
    parts: list[str] = []
    if answer.status is AnswerStatus.NO_EVIDENCE:
        return f"<p><b>{escape(t('ui.conversation.no_evidence'))}</b></p>"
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
) -> str:
    """Readable sentence for a proposal (R3: the user confirms what they read)."""
    params = proposal.action.params
    number = target_id(proposal.target) or 0
    project = project_of(number) if proposal.target.startswith("project:") else None
    project_title = project.title if project else proposal.target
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
            due = t("ui.proposals.due_suffix", due=params["due"]) if params.get("due") else ""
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
    return text + t("ui.proposals.version", version=proposal.target_version)


def _value(field: str, value: object) -> str:
    if field == "status":
        return status_label(str(value))
    return str(value) if value else t("status.none")
