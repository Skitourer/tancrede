"""Outlook actions under strong confirmation (issue #38, SPEC §17).

The only module that calls `Send` or `Respond`. Each action is built the same way for
the preview and for the execution: the item Outlook would send is built (unsaved),
read back (real recipients, as Outlook resolved them), and executed only if the
caller's check accepts what was read. A mail is sent from a draft saved in Drafts
first; deleting only moves to Deleted Items, never deletes for good.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from tancrede.adapters.outlook import (
    CLASS_APPOINTMENT,
    FOLDER_CALENDAR,
    MEETING_RECEIVED,
    Connect,
    DateFormat,
    com_errors,
    connect_outlook,
    local_time,
    occurrence_ref,
    windows_date_format,
)
from tancrede.adapters.outlook_actions import (
    FOLDER_DELETED,
    FOLDER_DRAFTS,
    ITEM_APPOINTMENT,
    ITEM_MAIL,
    Draft,
    fill_draft,
)
from tancrede.domain.errors import InvalidInput, SourceUnavailable, StaleVersion
from tancrede.domain.proposals import ActionKind
from tancrede.domain.strong_actions import Recipient, StrongPreview

log = logging.getLogger(__name__)

# Outlook object model constants (OlMailRecipientType, OlMeetingStatus, OlMeetingResponse).
RECIPIENT_FIELDS = {1: "to", 2: "cc", 3: "bcc"}
MEETING = 1
MEETING_CANCELED = 5  # olMeetingCanceled: Send then tells the attendees
DECLINE = 4  # olMeetingDeclined
RESPONSE_CODES = {"tentative": 2, "accept": 3, "decline": 4}
DISCARD = 1  # olDiscard: an item built for a preview is never kept
EVENT_DAYS_BACK, EVENT_DAYS_AHEAD = 1, 60
MAX_EVENTS_SCANNED = 2_000

type Check = Callable[[StrongPreview], bool]


@dataclass(frozen=True)
class Meeting:
    title: str
    start: datetime
    minutes: int
    attendees: tuple[str, ...]
    location: str = ""
    body: str = ""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _smtp(recipient: Any) -> str:
    """SMTP address, also for Exchange users (whose `Address` is an internal name)."""
    entry = recipient.AddressEntry
    if entry is not None and _text(entry.Type) == "EX":
        user = entry.GetExchangeUser()
        if user is not None and _text(user.PrimarySmtpAddress):
            return _text(user.PrimarySmtpAddress)
    return _text(recipient.Address)


def _recipients(item: Any) -> tuple[Recipient, ...]:
    recipients = item.Recipients
    found: list[Recipient] = []
    for index in range(1, int(recipients.Count) + 1):
        recipient = recipients.Item(index)
        field = RECIPIENT_FIELDS.get(int(recipient.Type), "to")
        found.append(Recipient(_smtp(recipient), _text(recipient.Name), field))
    return tuple(found)


def _attachments(item: Any) -> tuple[str, ...]:
    attachments = item.Attachments
    return tuple(_text(attachments.Item(i).FileName) for i in range(1, int(attachments.Count) + 1))


class OutlookStrongWriter:
    def __init__(
        self,
        connect: Connect,
        com_errors: tuple[type[BaseException], ...],
        date_format: DateFormat,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._connect = connect
        self._com_errors = com_errors
        self._date_format = date_format
        self._now = now

    # --- send ---------------------------------------------------------------------------

    def send_mail(
        self,
        draft: Draft,
        original: str | None,
        check: Check | None,
        saved_draft: str | None = None,
    ) -> StrongPreview:
        """Preview (`check` None) or send: saved in Drafts, read back, sent if accepted.
        `saved_draft`: EntryID of the same mail saved as a draft by a card; still unsent in
        Drafts, it is the item previewed and sent, as it is now in Outlook."""

        def build(namespace: Any) -> Any:
            existing = self._unsent_draft(namespace, saved_draft) if saved_draft else None
            if existing is not None:
                existing.Recipients.ResolveAll()
                return existing
            if draft.mode == "new":
                item = namespace.Application.CreateItem(ITEM_MAIL)
            else:
                source = self._item(namespace, original or "")
                create = {"reply": "Reply", "reply_all": "ReplyAll", "forward": "Forward"}
                item = getattr(source, create[draft.mode])()
            fill_draft(item, draft, save=False)
            item.Recipients.ResolveAll()
            return item

        return self._run(ActionKind.MAIL_SEND, build, self._describe_mail, check)

    def _unsent_draft(self, namespace: Any, entry_id: str) -> Any | None:
        """The draft if it is still unsent in Drafts; moved, sent or gone: None."""
        try:
            item = namespace.GetItemFromID(entry_id)
            drafts = namespace.GetDefaultFolder(FOLDER_DRAFTS)
            if item.Parent.EntryID == drafts.EntryID and not item.Sent:
                return item
        except self._com_errors:
            pass  # deleted by the person: a new mail is built instead
        return None

    def _describe_mail(self, item: Any) -> StrongPreview:
        return StrongPreview(
            kind=ActionKind.MAIL_SEND,
            recipients=_recipients(item),
            subject=_text(item.Subject),
            body=str(item.Body or ""),
            attachments=_attachments(item),
        )

    # --- invite -------------------------------------------------------------------------

    def invite(self, meeting: Meeting, check: Check | None) -> StrongPreview:
        def build(namespace: Any) -> Any:
            item = namespace.Application.CreateItem(ITEM_APPOINTMENT)
            item.MeetingStatus = MEETING
            item.Subject = meeting.title
            item.Start = meeting.start
            item.End = meeting.start + timedelta(minutes=meeting.minutes)
            item.Location = meeting.location
            item.Body = meeting.body
            for address in meeting.attendees:
                item.Recipients.Add(address)
            item.Recipients.ResolveAll()
            return item

        return self._run(ActionKind.MEETING_INVITE, build, self._describe_meeting, check)

    def _describe_meeting(self, item: Any) -> StrongPreview:
        return StrongPreview(
            kind=ActionKind.MEETING_INVITE,
            recipients=tuple(
                Recipient(r.address, r.name, "to" if r.field == "to" else "cc")
                for r in _recipients(item)
            ),
            subject=_text(item.Subject),
            body=str(item.Body or ""),
            details=_times(item),
        )

    def _run(
        self,
        kind: ActionKind,
        build: Callable[[Any], Any],
        describe: Callable[[Any], StrongPreview],
        check: Check | None,
    ) -> StrongPreview:
        namespace = self._namespace()
        item = self._call(lambda: build(namespace))
        preview = self._call(lambda: describe(item))
        if check is None:
            self._call(lambda: item.Close(DISCARD))
            return preview
        if not check(preview):
            self._call(lambda: item.Close(DISCARD))
            raise StaleVersion("strong_changed")
        self._call(item.Save)  # visible in Drafts (or the calendar) before it leaves
        saved = self._call(lambda: describe(item))
        if not check(saved):
            raise StaleVersion("strong_changed")  # kept as a draft, nothing sent
        self._call(item.Send)
        log.info("outlook.strong", extra={"code": kind.value, "count": len(saved.recipients)})
        return saved

    # --- delete -------------------------------------------------------------------------

    def delete(self, entry_id: str, check: Check | None) -> StrongPreview:
        """To Deleted Items only; an item already there is refused (that would be final)."""
        namespace = self._namespace()
        item = self._item(namespace, entry_id)
        deleted = self._call(lambda: namespace.GetDefaultFolder(FOLDER_DELETED))
        preview = self._call(lambda: self._describe_deleted(item))
        if self._call(lambda: item.Parent.EntryID == deleted.EntryID):
            raise InvalidInput("outlook_delete_final")
        if check is None:
            return preview
        if not check(preview):
            raise StaleVersion("strong_changed")
        self._call(lambda: item.Move(deleted))
        log.info("outlook.strong", extra={"code": ActionKind.MAIL_DELETE.value, "count": 1})
        return preview

    def _describe_deleted(self, item: Any) -> StrongPreview:
        sender = _text(item.SenderName)
        address = _text(item.SenderEmailAddress)
        return StrongPreview(
            kind=ActionKind.MAIL_DELETE,
            subject=_text(item.Subject),
            body=str(item.Body or ""),
            details=(
                ("sender", f"{sender} <{address}>" if address else sender),
                ("received", f"{local_time(item.ReceivedTime):%Y-%m-%d %H:%M}"),
                ("folder", _text(item.Parent.FolderPath) or _text(item.Parent.Name)),
            ),
            version=local_time(item.LastModificationTime).isoformat(),
        )

    # --- respond ------------------------------------------------------------------------

    def respond(self, ref: str, response: str, check: Check | None) -> StrongPreview:
        """Answer an invitation received; the answer goes to the organiser."""
        if response not in RESPONSE_CODES:
            raise InvalidInput("invalid_value", field="response", value=response)
        item = self._occurrence(ref)
        if self._call(lambda: int(item.MeetingStatus)) != MEETING_RECEIVED:
            raise InvalidInput("not_an_invitation")
        preview = self._call(lambda: self._describe_invitation(item, response))
        if check is None:
            return preview
        if not check(preview):
            raise StaleVersion("strong_changed")
        answer = self._call(lambda: item.Respond(RESPONSE_CODES[response], True))
        self._call(answer.Send)
        log.info("outlook.strong", extra={"code": ActionKind.MEETING_RESPOND.value, "count": 1})
        return preview

    # --- delete an event ----------------------------------------------------------------

    def delete_event(self, ref: str, check: Check | None) -> StrongPreview:
        """To Deleted Items; an own meeting is cancelled first (the attendees are told), an
        invitation received is declined first (the organiser is told). An occurrence of a
        recurring series is refused: Outlook cannot move it, only delete it for good."""
        namespace = self._namespace()
        item = self._occurrence(ref)
        if self._call(lambda: bool(item.IsRecurring)):
            raise InvalidInput("event_recurring")
        preview = self._call(lambda: self._describe_event(item))
        if check is None:
            return preview
        if not check(preview):
            raise StaleVersion("strong_changed")
        effect = dict(preview.details)["effect"]
        deleted = self._call(lambda: namespace.GetDefaultFolder(FOLDER_DELETED))
        remaining: Any | None = item
        if effect == "cancel":

            def cancel() -> None:
                item.MeetingStatus = MEETING_CANCELED
                item.Send()

            self._call(cancel)
        elif effect == "decline":
            entry_id = self._call(lambda: _text(item.EntryID))
            answer = self._call(lambda: item.Respond(DECLINE, True))
            self._call(answer.Send)
            remaining = self._present(namespace, entry_id)
        if remaining is not None:
            self._call(lambda: remaining.Move(deleted))
        log.info("outlook.strong", extra={"code": ActionKind.EVENT_DELETE.value, "count": 1})
        return preview

    def _present(self, namespace: Any, entry_id: str) -> Any | None:
        """The item if still in the store: Outlook may remove a declined invitation itself."""
        try:
            return namespace.GetItemFromID(entry_id)
        except self._com_errors:
            log.info("outlook.declined_removed", extra={"code": "already_removed"})
            return None

    def _describe_event(self, item: Any) -> StrongPreview:
        status = int(item.MeetingStatus or 0)
        effect = {MEETING: "cancel", MEETING_RECEIVED: "decline"}.get(status, "delete")
        organizer = (("organizer", _text(item.Organizer)),) if effect == "decline" else ()
        return StrongPreview(
            kind=ActionKind.EVENT_DELETE,
            # Only an own meeting tells people: they are the recipients to vet.
            recipients=_recipients(item) if effect == "cancel" else (),
            subject=_text(item.Subject),
            details=(("effect", effect), *organizer, *_times(item)),
            version=local_time(item.LastModificationTime).isoformat(),
        )

    def _describe_invitation(self, item: Any, response: str) -> StrongPreview:
        # The organiser sent the invitation: a detail, not a recipient to vet.
        return StrongPreview(
            kind=ActionKind.MEETING_RESPOND,
            subject=_text(item.Subject),
            details=(("response", response), ("organizer", _text(item.Organizer)), *_times(item)),
            version=local_time(item.LastModificationTime).isoformat(),
        )

    def _occurrence(self, ref: str) -> Any:
        namespace = self._namespace()
        today = self._now().replace(hour=0, minute=0, second=0, microsecond=0)
        start = today - timedelta(days=EVENT_DAYS_BACK)
        end = today + timedelta(days=EVENT_DAYS_AHEAD)

        def find() -> Any:
            items = namespace.GetDefaultFolder(FOLDER_CALENDAR).Items
            items.Sort("[Start]")
            items.IncludeRecurrences = True
            window = (
                f"[Start] < '{self._date_format(end)}' AND [End] > '{self._date_format(start)}'"
            )
            restricted = items.Restrict(window)
            item = restricted.GetFirst()
            scanned = 0
            while item is not None and scanned < MAX_EVENTS_SCANNED:
                scanned += 1
                if item.Class == CLASS_APPOINTMENT and (
                    occurrence_ref(_text(item.EntryID), local_time(item.Start)) == ref
                ):
                    return item
                item = restricted.GetNext()
            return None

        item = self._call(find)
        if item is None:
            raise SourceUnavailable("outlook_item_gone")
        return item

    # --- COM ----------------------------------------------------------------------------

    def _namespace(self) -> Any:
        try:
            return self._connect()
        except self._com_errors:
            raise SourceUnavailable("outlook_unavailable") from None

    def _item(self, namespace: Any, entry_id: str) -> Any:
        try:
            return namespace.GetItemFromID(entry_id)
        except self._com_errors:
            raise SourceUnavailable("outlook_item_gone") from None

    def _call(self, action: Callable[[], Any]) -> Any:
        try:
            return action()
        except self._com_errors as exc:
            log.info("outlook.write_failed", extra={"code": type(exc).__name__})
            raise SourceUnavailable("outlook_unavailable") from None


def _times(item: Any) -> tuple[tuple[str, str], ...]:
    start, end = local_time(item.Start), local_time(item.End)
    details = (("start", f"{start:%Y-%m-%d %H:%M}"), ("end", f"{end:%Y-%m-%d %H:%M}"))
    location = _text(item.Location)
    return (*details, ("location", location)) if location else details


def outlook_strong_writer() -> OutlookStrongWriter:
    """The writer on the real Outlook; refused outside Windows (SPEC §17)."""
    if sys.platform != "win32":
        raise SourceUnavailable("outlook_windows_only")
    return OutlookStrongWriter(connect_outlook, com_errors(), windows_date_format)
