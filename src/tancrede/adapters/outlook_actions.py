"""Reversible writes to the local classic Outlook (issue #37, SPEC §17).

Only changes that stay in the mailbox and can be undone: read state, move to a
folder other than Deleted Items, draft saved in Drafts, appointment without
attendees. No code path here sends, deletes or answers anything: `Send`, `Delete`
and `Respond` are never called.
"""

from __future__ import annotations

import html
import logging
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from tancrede.adapters.outlook import Connect, com_errors, connect_outlook, find_folder, local_time
from tancrede.domain.errors import InvalidInput, SourceUnavailable

log = logging.getLogger(__name__)

# Outlook object model constants (OlDefaultFolders, OlItemType, OlBodyFormat).
FOLDER_DELETED = 3
FOLDER_DRAFTS = 16  # olFolderDrafts
ITEM_MAIL = 0
ITEM_APPOINTMENT = 1
FORMAT_HTML = 2
DRAFT_MODES = ("new", "reply", "reply_all", "forward")
BODY_TAG = re.compile(r"<body[^>]*>", re.IGNORECASE)


@dataclass(frozen=True)
class Draft:
    mode: str  # one of DRAFT_MODES
    body: str
    subject: str = ""
    to: tuple[str, ...] = ()
    cc: tuple[str, ...] = ()


@dataclass(frozen=True)
class Appointment:
    title: str
    start: datetime
    minutes: int
    location: str = ""


class OutlookWriter:
    """Writes on items found by their Outlook EntryID."""

    def __init__(self, connect: Connect, com_errors: tuple[type[BaseException], ...]) -> None:
        self._connect = connect
        self._com_errors = com_errors

    def version(self, entry_id: str) -> int | None:
        """Last change of the item (seconds), None when it is gone."""
        namespace = self._namespace()
        try:
            item = namespace.GetItemFromID(entry_id)
            return int(local_time(item.LastModificationTime).timestamp())
        except self._com_errors:
            return None

    def set_read(self, entry_id: str, read: bool) -> None:
        item = self._item(entry_id)

        def mark() -> None:
            item.UnRead = not read
            item.Save()

        self._call(mark)

    def move(self, entry_id: str, folder_name: str) -> None:
        namespace = self._namespace()
        item = self._item(entry_id, namespace)
        try:
            folder = find_folder(namespace, folder_name)
            deleted = namespace.GetDefaultFolder(FOLDER_DELETED)
        except self._com_errors:
            raise SourceUnavailable("outlook_folder", name=folder_name) from None
        if folder.EntryID == deleted.EntryID:  # deleting is #38, with a strong confirmation
            raise InvalidInput("outlook_move_deleted")
        self._call(lambda: item.Move(folder))

    def create_draft(self, draft: Draft, entry_id: str | None = None) -> str:
        """Saved in Drafts, never sent; returns the draft's EntryID."""
        namespace = self._namespace()
        if draft.mode == "new":
            message = self._call(lambda: namespace.Application.CreateItem(ITEM_MAIL))
        else:
            original = self._item(entry_id or "", namespace)
            create = {"reply": "Reply", "reply_all": "ReplyAll", "forward": "Forward"}[draft.mode]
            message = self._call(lambda: getattr(original, create)())
        self._call(lambda: fill_draft(message, draft))
        return str(self._call(lambda: message.EntryID) or "")

    def create_appointment(self, appointment: Appointment) -> None:
        """Personal appointment: no recipient is ever added, so no invitation can leave."""
        namespace = self._namespace()
        item = self._call(lambda: namespace.Application.CreateItem(ITEM_APPOINTMENT))

        def fill() -> None:
            item.Subject = appointment.title
            item.Start = appointment.start
            item.End = appointment.start + timedelta(minutes=appointment.minutes)
            item.Location = appointment.location
            item.Save()

        self._call(fill)

    def _namespace(self) -> Any:
        try:
            return self._connect()
        except self._com_errors:
            raise SourceUnavailable("outlook_unavailable") from None

    def _item(self, entry_id: str, namespace: Any = None) -> Any:
        try:
            return (namespace or self._namespace()).GetItemFromID(entry_id)
        except self._com_errors:
            raise SourceUnavailable("outlook_item_gone") from None

    def _call(self, action: Callable[[], Any]) -> Any:
        try:
            return action()
        except self._com_errors as exc:
            log.info("outlook.write_failed", extra={"code": type(exc).__name__})
            raise SourceUnavailable("outlook_unavailable") from None


def fill_draft(message: Any, draft: Draft, *, save: bool = True) -> None:
    """Fill addressees, subject and body; the quoted thread of a reply or forward stays below."""
    if draft.to:
        message.To = "; ".join(draft.to)
    if draft.cc:
        message.CC = "; ".join(draft.cc)
    if draft.subject:
        message.Subject = draft.subject
    if message.BodyFormat == FORMAT_HTML and BODY_TAG.search(str(message.HTMLBody or "")):
        paragraphs = "".join(f"<p>{html.escape(p)}</p>" for p in draft.body.split("\n"))
        message.HTMLBody = BODY_TAG.sub(lambda m: m.group(0) + paragraphs, message.HTMLBody, 1)
    else:  # plain text: the quoted thread (reply, forward) stays below
        existing = str(message.Body or "")
        message.Body = f"{draft.body}\n\n{existing}" if existing else draft.body
    if save:
        message.Save()


def outlook_writer() -> OutlookWriter:
    """The writer on the real Outlook; refused outside Windows (SPEC §17)."""
    if sys.platform != "win32":
        raise SourceUnavailable("outlook_windows_only")
    return OutlookWriter(connect_outlook, com_errors())
