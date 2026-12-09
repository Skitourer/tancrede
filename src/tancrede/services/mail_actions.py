"""Reversible Outlook actions behind proposal cards (issue #37, SPEC §17).

The model only proposes; this module checks each action against `outlook.actions`,
normalises it, gives the version of its target (checked again just before execution)
and runs it through `OutlookWriter`. Nothing here can send, delete or invite.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from tancrede.adapters.outlook_actions import DRAFT_MODES, Appointment, Draft, OutlookWriter
from tancrede.domain.errors import InvalidInput
from tancrede.domain.proposals import (
    MAIL_TARGET,
    NEW_APPOINTMENT,
    NEW_MAIL,
    Action,
    ActionKind,
)
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.policy.pseudonyms import EMAIL_PATTERN

log = logging.getLogger(__name__)

# `outlook.actions` names (config.toml) → action kinds.
CONFIG_NAMES: dict[str, ActionKind] = {
    "read_state": ActionKind.MAIL_READ,
    "move": ActionKind.MAIL_MOVE,
    "draft": ActionKind.MAIL_DRAFT,
    "appointment": ActionKind.APPOINTMENT,
}
# Folder names that mean deleting; the writer also compares the real folder.
DELETED_NAMES = frozenset(
    {"deleted items", "éléments supprimés", "elements supprimes", "corbeille", "trash"}
)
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
    ) -> None:
        self._writer = writer
        self._items = items
        self._enabled = frozenset(CONFIG_NAMES[name] for name in enabled)
        self._known = known_address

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
            case ActionKind.MAIL_DRAFT:
                return Action(action.kind, self._draft(p, target))
            case ActionKind.APPOINTMENT:
                return Action(action.kind, self._appointment(p, target))
            case _:
                raise InvalidInput("action_target", action=action.kind, target=target)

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

    def _mail(self, target: str) -> dict[str, str]:
        """Source name of an indexed email; excluded or unknown emails get no card."""
        reference = self._items.reference(_digest(target))
        if reference is None:
            raise InvalidInput("unknown_target", target=target)
        return {"mail": reference}

    def version(self, target: str) -> int | None:
        if target in (NEW_MAIL, NEW_APPOINTMENT):
            return 0
        entry_id = self._items.entry_id(target.removeprefix(MAIL_TARGET))
        return self._writer.version(entry_id) if entry_id else None

    def execute(self, action: Action, target: str) -> None:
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
                self._writer.create_draft(draft, original)
            case ActionKind.APPOINTMENT:
                start = datetime.fromisoformat(p["start"])
                self._writer.create_appointment(
                    Appointment(p["title"], start, p["minutes"], p["location"])
                )
            case _:
                raise InvalidInput("action_target", action=checked.kind, target=target)
        # Local action log: kind and count only, never content or address.
        log.info("outlook.action", extra={"code": checked.kind.value, "count": 1})

    def _entry(self, target: str) -> str:
        entry_id = self._items.entry_id(_digest(target))
        if entry_id is None:
            raise InvalidInput("unknown_target", target=target)
        return entry_id
