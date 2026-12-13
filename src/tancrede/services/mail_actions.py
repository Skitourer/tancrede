"""Outlook actions behind proposal cards (issues #37 and #38, SPEC §17).

The model only proposes; this module checks each action against `outlook.actions`,
normalises it, gives the version of its target (checked again just before execution)
and runs it. Reversible actions run from their card through `OutlookWriter`. Sending,
deleting, inviting and answering never run from a card: `execute` refuses them, and
`execute_strong` runs them only when Outlook still shows the fingerprint confirmed in
the strong dialog.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

from tancrede.adapters.outlook_actions import DRAFT_MODES, Appointment, Draft, OutlookWriter
from tancrede.adapters.outlook_strong import Check, Meeting, OutlookStrongWriter
from tancrede.domain.calendar import CalendarEvent
from tancrede.domain.errors import InvalidInput, StaleVersion
from tancrede.domain.proposals import (
    EVENT_TARGET,
    MAIL_TARGET,
    NEW_APPOINTMENT,
    NEW_MAIL,
    Action,
    ActionKind,
)
from tancrede.domain.strong_actions import RESPONSES, STRONG_ACTIONS, StrongPreview, is_external
from tancrede.persistence.draft_repository import DraftRepository
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.policy.pseudonyms import EMAIL_PATTERN

log = logging.getLogger(__name__)

# `outlook.actions` names (config.toml) → action kinds.
CONFIG_NAMES: dict[str, ActionKind] = {
    "read_state": ActionKind.MAIL_READ,
    "move": ActionKind.MAIL_MOVE,
    "draft": ActionKind.MAIL_DRAFT,
    "appointment": ActionKind.APPOINTMENT,
    # Strong confirmation (#38): prepared by the card, run from the strong dialog only.
    "send": ActionKind.MAIL_SEND,
    "delete": ActionKind.MAIL_DELETE,
    "invite": ActionKind.MEETING_INVITE,
    "respond": ActionKind.MEETING_RESPOND,
    "delete_event": ActionKind.EVENT_DELETE,
}
# Folder names that mean deleting; the writer also compares the real folder.
DELETED_NAMES = frozenset(
    {"deleted items", "éléments supprimés", "elements supprimes", "corbeille", "trash"}
)
STRONG_NAMES = frozenset({"send", "delete", "invite", "respond", "delete_event"})
MIN_MINUTES, MAX_MINUTES, DEFAULT_MINUTES = 5, 24 * 60, 60
ATTENDEE_KEYS = frozenset({"attendees", "to", "cc", "bcc", "recipients"})


def _text(params: dict[str, Any], key: str, *, required: bool = False) -> str:
    value = str(params.get(key) or "").strip()
    if required and not value:
        raise InvalidInput("field_required", field=key)
    return value


def _addresses(params: dict[str, Any], key: str) -> list[str]:
    raw: object = params.get(key) or []
    values: list[object] = (
        list(raw) if isinstance(raw, list) else list(re.split(r"[;,]", str(raw)))  # pyright: ignore[reportUnknownArgumentType]
    )
    addresses = [str(v).strip() for v in values if str(v).strip()]
    for address in addresses:
        if not EMAIL_PATTERN.fullmatch(address):
            raise InvalidInput("invalid_address", value=address)
    return addresses


def _digest(target: str) -> str:
    digest = target.removeprefix(MAIL_TARGET)
    if not target.startswith(MAIL_TARGET) or target == NEW_MAIL or not digest:
        raise InvalidInput("action_target", action="mail", target=target)
    return digest


class MailActions:
    def __init__(
        self,
        writer: OutlookWriter,
        items: MailItemRepository,
        enabled: frozenset[str],
        known_address: Callable[[str], bool],
        strong: OutlookStrongWriter | None = None,
        internal_domains: frozenset[str] = frozenset(),
        changed: Callable[[], None] = lambda: None,
        drafts: DraftRepository | None = None,
        event: Callable[[str], CalendarEvent | None] | None = None,
    ) -> None:
        self._writer = writer
        self._changed = changed  # the emails listed to the agent are read again
        self._drafts = drafts  # drafts saved by a card, sent as such by a send card
        self._items = items
        # Short id → the event as the calendar lists it (classified, private ones without
        # id), so a card names the event instead of its id.
        self._event = event
        names = enabled if strong is not None else enabled - STRONG_NAMES
        self._enabled = frozenset(CONFIG_NAMES[name] for name in names)
        self._known = known_address
        self._strong = strong
        self._internal = frozenset(d.casefold() for d in internal_domains)

    @property
    def enabled(self) -> frozenset[ActionKind]:
        return self._enabled

    def validate(self, action: Action, target: str) -> Action:
        """Normalised copy; raises `InvalidInput` when off, invalid or not reversible."""
        if action.kind not in self._enabled:
            raise InvalidInput("outlook_action_off", action=action.kind.value)
        p = action.params
        match action.kind:
            case ActionKind.MAIL_READ:
                return Action(action.kind, {"read": bool(p.get("read")), **self._mail(target)})
            case ActionKind.MAIL_MOVE:
                folder = _text(p, "folder", required=True)
                if folder.strip("/").casefold() in DELETED_NAMES:
                    raise InvalidInput("outlook_move_deleted")
                return Action(action.kind, {"folder": folder, **self._mail(target)})
            case ActionKind.MAIL_DRAFT | ActionKind.MAIL_SEND:
                return Action(action.kind, self._draft(p, target))
            case ActionKind.APPOINTMENT:
                return Action(action.kind, self._appointment(p, target))
            case ActionKind.MAIL_DELETE:
                return Action(action.kind, self._mail(target))
            case ActionKind.MEETING_INVITE:
                return Action(action.kind, self._meeting(p, target))
            case ActionKind.MEETING_RESPOND:
                return Action(action.kind, self._response(p, target))
            case ActionKind.EVENT_DELETE:
                return Action(action.kind, self._calendar_event(target, "event_delete"))
            case _:
                raise InvalidInput("action_target", action=action.kind, target=target)

    def _response(self, p: dict[str, Any], target: str) -> dict[str, str]:
        response = _text(p, "response", required=True)
        if response not in RESPONSES:
            raise InvalidInput("invalid_value", field="response", value=response)
        return {"response": response, **self._calendar_event(target, "meeting_respond")}

    def _calendar_event(self, target: str, action: str) -> dict[str, str]:
        """Short id, subject, organiser and start of a listed event; others get no card."""
        ref = target.removeprefix(EVENT_TARGET)
        if not target.startswith(EVENT_TARGET) or not ref:
            raise InvalidInput("action_target", action=action, target=target)
        if self._event is None:
            return {"event": ref}
        found = self._event(ref)
        if found is None:
            raise InvalidInput("unknown_target", target=target)
        return {
            "event": ref,
            "subject": found.subject,
            "organizer": found.organizer,
            "start": found.start.isoformat(timespec="minutes"),
        }

    def _draft(self, p: dict[str, Any], target: str) -> dict[str, Any]:
        mode = _text(p, "mode") or "new"
        if mode not in DRAFT_MODES:
            raise InvalidInput("invalid_value", field="mode", value=mode)
        if (mode == "new") != (target == NEW_MAIL):
            raise InvalidInput("action_target", action="mail_draft", target=target)
        original = self._mail(target) if mode != "new" else {}
        to, cc = _addresses(p, "to"), _addresses(p, "cc")
        if mode in ("new", "forward") and not to:
            raise InvalidInput("field_required", field="to")
        if mode in ("reply", "reply_all") and (to or cc):
            raise InvalidInput("reply_recipients")  # Outlook fills them from the email
        return {
            "mode": mode,
            "to": to,
            "cc": cc,
            "subject": _text(p, "subject"),
            "body": _text(p, "body", required=True),
            # Shown on the card: never seen in an email or a conversation so far.
            "unknown": [a for a in to + cc if not self._known(a)],
            **original,
        }

    def _appointment(self, p: dict[str, Any], target: str) -> dict[str, Any]:
        if target != NEW_APPOINTMENT:
            raise InvalidInput("action_target", action="appointment", target=target)
        if any(p.get(key) for key in ATTENDEE_KEYS):  # invitations are #38
            raise InvalidInput("appointment_attendees")
        try:
            start = datetime.fromisoformat(_text(p, "start", required=True))
        except ValueError:
            raise InvalidInput("invalid_date", value=p.get("start")) from None
        try:
            minutes = int(p.get("minutes") or DEFAULT_MINUTES)
        except (TypeError, ValueError):
            raise InvalidInput("invalid_value", field="minutes", value=p.get("minutes")) from None
        if not MIN_MINUTES <= minutes <= MAX_MINUTES:
            raise InvalidInput("invalid_value", field="minutes", value=minutes)
        return {
            "title": _text(p, "title", required=True),
            "start": start.replace(tzinfo=None, second=0, microsecond=0).isoformat(),
            "minutes": minutes,
            "location": _text(p, "location"),
        }

    def _meeting(self, p: dict[str, Any], target: str) -> dict[str, Any]:
        attendees = _addresses(p, "attendees")
        if not attendees:
            raise InvalidInput("field_required", field="attendees")
        without = {k: v for k, v in p.items() if k not in ATTENDEE_KEYS}
        return {
            **self._appointment(without, target),
            "attendees": attendees,
            "body": _text(p, "body"),
            "unknown": [a for a in attendees if not self._known(a)],
        }

    def _mail(self, target: str) -> dict[str, str]:
        """Source name of an indexed email; excluded or unknown emails get no card."""
        reference = self._items.reference(_digest(target))
        if reference is None:
            raise InvalidInput("unknown_target", target=target)
        return {"mail": reference}

    def version(self, target: str) -> int | None:
        if target in (NEW_MAIL, NEW_APPOINTMENT) or target.startswith(EVENT_TARGET):
            return 0  # strong actions compare their whole preview instead
        entry_id = self._items.entry_id(target.removeprefix(MAIL_TARGET))
        return self._writer.version(entry_id) if entry_id else None

    def execute(self, action: Action, target: str) -> None:
        if action.kind in STRONG_ACTIONS:  # never from a card: only `execute_strong`
            raise InvalidInput("strong_confirmation_required")
        checked = self.validate(action, target)  # config may have changed since the card
        p = checked.params
        match checked.kind:
            case ActionKind.MAIL_READ:
                self._writer.set_read(self._entry(target), p["read"])
            case ActionKind.MAIL_MOVE:
                self._writer.move(self._entry(target), p["folder"])
            case ActionKind.MAIL_DRAFT:
                draft = Draft(p["mode"], p["body"], p["subject"], tuple(p["to"]), tuple(p["cc"]))
                original = None if p["mode"] == "new" else self._entry(target)
                saved = self._writer.create_draft(draft, original)
                if self._drafts is not None and saved:
                    self._drafts.remember(draft_fingerprint(draft, original), saved)
            case ActionKind.APPOINTMENT:
                start = datetime.fromisoformat(p["start"])
                self._writer.create_appointment(
                    Appointment(p["title"], start, p["minutes"], p["location"])
                )
            case _:
                raise InvalidInput("action_target", action=checked.kind, target=target)
        self._changed()
        # Local action log: kind and count only, never content or address.
        log.info("outlook.action", extra={"code": checked.kind.value, "count": 1})

    # --- strong confirmation (#38) -------------------------------------------------------

    def preview(self, action: Action, target: str) -> StrongPreview:
        """What would really happen, read from Outlook; nothing is done."""
        return self._flag(self._strong_run(self.validate(action, target), target, None))

    def execute_strong(
        self, action: Action, target: str, fingerprint: str, accepted_unknown: bool
    ) -> StrongPreview:
        """Runs only if Outlook still shows exactly what was confirmed."""
        checked = self.validate(action, target)
        current = self.preview(checked, target)
        if current.fingerprint != fingerprint:
            raise StaleVersion("strong_changed")
        if current.unknown and not accepted_unknown:
            raise InvalidInput("unknown_not_accepted")
        done = self._strong_run(checked, target, lambda seen: seen.fingerprint == fingerprint)
        self._changed()
        return self._flag(done)

    def _strong_run(self, checked: Action, target: str, check: Check | None) -> StrongPreview:
        if self._strong is None or checked.kind not in STRONG_ACTIONS:
            raise InvalidInput("outlook_action_off", action=checked.kind.value)
        p = checked.params
        match checked.kind:
            case ActionKind.MAIL_SEND:
                draft = Draft(p["mode"], p["body"], p["subject"], tuple(p["to"]), tuple(p["cc"]))
                original = None if p["mode"] == "new" else self._entry(target)
                if self._drafts is None:
                    return self._strong.send_mail(draft, original, check)
                fingerprint = draft_fingerprint(draft, original)
                saved = self._drafts.find(fingerprint)
                sent = self._strong.send_mail(draft, original, check, saved)
                if check is not None:  # sent: that draft is gone from Drafts
                    self._drafts.forget(fingerprint)
                return sent
            case ActionKind.MAIL_DELETE:
                return self._strong.delete(self._entry(target), check)
            case ActionKind.MEETING_INVITE:
                start = datetime.fromisoformat(p["start"])
                meeting = Meeting(
                    p["title"], start, p["minutes"], tuple(p["attendees"]), p["location"], p["body"]
                )
                return self._strong.invite(meeting, check)
            case ActionKind.EVENT_DELETE:
                return self._strong.delete_event(p["event"], check)
            case _:
                return self._strong.respond(p["event"], p["response"], check)

    def _flag(self, preview: StrongPreview) -> StrongPreview:
        recipients = tuple(
            replace(
                r,
                external=is_external(r.address, self._internal),
                unknown=not self._known(r.address),
            )
            for r in preview.recipients
        )
        return replace(preview, recipients=recipients)

    def _entry(self, target: str) -> str:
        entry_id = self._items.entry_id(_digest(target))
        if entry_id is None:
            raise InvalidInput("unknown_target", target=target)
        return entry_id


def draft_fingerprint(draft: Draft, original: str | None) -> str:
    """Same mail, same hash: a send card with a draft card's arguments finds its draft."""
    content = [draft.mode, original or "", *draft.to, "|", *draft.cc, draft.subject, draft.body]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()
