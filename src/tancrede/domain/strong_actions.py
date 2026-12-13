"""Actions that leave the mailbox or cannot be undone (issue #38), pure.

Send, delete (to Deleted Items only), invite, answer an invitation, delete an event. The
chat card only prepares them; a dialog built by code shows a `StrongPreview` read from Outlook, and
the action runs only if the preview read again just before execution has the same
fingerprint: what is confirmed is what is executed.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from tancrede.domain.proposals import ActionKind

STRONG_ACTIONS = frozenset(
    {
        ActionKind.MAIL_SEND,
        ActionKind.MAIL_DELETE,
        ActionKind.MEETING_INVITE,
        ActionKind.MEETING_RESPOND,
        ActionKind.EVENT_DELETE,
    }
)
RESPONSES = ("accept", "tentative", "decline")


@dataclass(frozen=True)
class Recipient:
    address: str
    name: str = ""
    field: str = "to"  # to, cc, bcc
    external: bool = False  # outside the person's own domains
    unknown: bool = False  # never seen in an email or a conversation so far


@dataclass(frozen=True)
class StrongPreview:
    """Everything the strong dialog shows; built by code, never by model text."""

    kind: ActionKind
    recipients: tuple[Recipient, ...] = ()
    subject: str = ""
    body: str = ""
    attachments: tuple[str, ...] = ()
    details: tuple[tuple[str, str], ...] = ()  # (label key, value): folder, date, place…
    version: str = ""  # state of the item in Outlook, when there is one

    @property
    def unknown(self) -> tuple[Recipient, ...]:
        return tuple(r for r in self.recipients if r.unknown)

    @property
    def external(self) -> tuple[Recipient, ...]:
        return tuple(r for r in self.recipients if r.external)

    @property
    def fingerprint(self) -> str:
        """Hash of everything shown; any change means a new confirmation."""
        content = {
            "kind": self.kind.value,
            "recipients": sorted((r.field, r.address.casefold()) for r in self.recipients),
            "subject": self.subject,
            "body": self.body,
            "attachments": list(self.attachments),
            "details": list(self.details),
            "version": self.version,
        }
        text = json.dumps(content, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()


def is_external(address: str, internal_domains: frozenset[str]) -> bool:
    """No known domain → every address counts as external (safer to over-warn)."""
    domain = address.rpartition("@")[2].casefold()
    return domain not in internal_domains
