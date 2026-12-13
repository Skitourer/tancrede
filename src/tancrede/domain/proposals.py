"""Action proposals (SPEC §2 item 7, R3, R6).

The set of actions is closed. Reversible Outlook actions (issue #37) are confirmed on
their card like any other. Sending, deleting (to Deleted Items), inviting and answering
an invitation (issue #38, `strong_actions`) are only prepared by their card and run
after a separate strong confirmation. An action is applied only after the user
confirms it and the target version is checked again.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ActionKind(StrEnum):
    CREATE_PROJECT = "create_project"
    SET_PROJECT_STATUS = "set_project_status"
    ADD_TASK = "add_task"
    SET_TASK = "set_task"
    MAIL_READ = "mail_read"  # mark an email as read or unread
    MAIL_MOVE = "mail_move"  # move an email to another Outlook folder
    MAIL_DRAFT = "mail_draft"  # draft saved in Drafts, never sent
    APPOINTMENT = "appointment"  # personal appointment, no attendees
    MAIL_SEND = "mail_send"  # strong confirmation (#38)
    MAIL_DELETE = "mail_delete"  # to Deleted Items only; strong confirmation
    MEETING_INVITE = "meeting_invite"  # appointment with attendees; strong confirmation
    MEETING_RESPOND = "meeting_respond"  # answer to the organiser; strong confirmation
    # Calendar event to Deleted Items; an own meeting is cancelled, an invitation declined.
    EVENT_DELETE = "event_delete"


OUTLOOK_ACTIONS = frozenset(
    {
        ActionKind.MAIL_READ,
        ActionKind.MAIL_MOVE,
        ActionKind.MAIL_DRAFT,
        ActionKind.APPOINTMENT,
        ActionKind.MAIL_SEND,
        ActionKind.MAIL_DELETE,
        ActionKind.MEETING_INVITE,
        ActionKind.MEETING_RESPOND,
        ActionKind.EVENT_DELETE,
    }
)


class ProposalState(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    STALE = "stale"  # target changed before execution; replaced by a new proposal


NEW_PROJECT = "project:new"
MAIL_TARGET = "mail:"  # followed by the email's short id (the `#…` of its source name)
NEW_MAIL = "mail:new"
NEW_APPOINTMENT = "calendar:new"
EVENT_TARGET = "event:"  # followed by a calendar occurrence's short id (#38)


@dataclass(frozen=True)
class Action:
    kind: ActionKind
    params: dict[str, Any]


@dataclass(frozen=True)
class Proposal:
    id: int
    target: str  # "project:new", "project:<id>", "task:<id>", "mail:<id>", "mail:new"…
    target_version: int
    action: Action
    state: ProposalState
    created_at: str
    replaced_by: int | None = None


def target_id(target: str) -> int | None:
    """Numeric id of `project:<id>` or `task:<id>`; None for `project:new` or garbage."""
    raw = target.partition(":")[2]
    return int(raw) if raw.isdigit() else None
