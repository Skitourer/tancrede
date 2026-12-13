"""Read access to the local classic Outlook through COM automation (SPEC §17).

Windows only, nothing installed, no server: Tancrède asks the Outlook already set up
on the computer, as a macro would. This module only reads properties; the confirmed,
reversible writes of issue #37 live in `outlook_actions`.

COM objects are untyped (`Any`); reading happens in small functions that turn them
into plain dataclasses at once, so the rest of the app never sees COM.
"""

from __future__ import annotations

import hashlib
import importlib
import logging
import re
import sys
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from tancrede.adapters.extraction import ExtractedDocument
from tancrede.config.settings import OutlookConfig
from tancrede.domain.calendar import CalendarEvent, ShowAs
from tancrede.domain.errors import SourceUnavailable

log = logging.getLogger(__name__)

# Outlook object model constants (OlDefaultFolders, OlObjectClass, OlSensitivity).
FOLDER_SENT = 5
FOLDER_INBOX = 6
FOLDER_CALENDAR = 9
CLASS_APPOINTMENT = 26
CLASS_MAIL = 43
PRIVATE_SENSITIVITIES = frozenset({2, 3})  # olPrivate, olConfidential
MEETING_RECEIVED = 3  # OlMeetingStatus.olMeetingReceived
SHOW_AS = {  # OlBusyStatus
    0: ShowAs.FREE,
    1: ShowAs.TENTATIVE,
    2: ShowAs.BUSY,
    3: ShowAs.OUT_OF_OFFICE,
    4: ShowAs.ELSEWHERE,
}

MAIL_KIND = "email"
MAIL_PREFIX = "outlook:"
MAX_BODY_CHARS = 20_000  # long threads repeat themselves; the start carries the content
MAX_EVENT_DETAIL_CHARS = 2_000
MAX_EVENTS_SCANNED = 1_000  # safety stop: recurring series are expanded by Outlook
# COM answers when no classic Outlook is registered (new Outlook only, or none at all):
# CO_E_CLASSSTRING and REGDB_E_CLASSNOTREG, as signed 32-bit HRESULT values.
NOT_INSTALLED_HRESULTS = frozenset({-2147221005, -2147221164})
OUTLOOK_PROG_ID = "Outlook.Application"

type Connect = Callable[[], Any]
type DateFormat = Callable[[datetime], str]


@dataclass(frozen=True)
class MailMessage:
    entry_id: str
    subject: str
    sender: str
    recipients: str
    received: datetime
    body: str
    categories: str = ""
    unread: bool = False


def occurrence_ref(entry_id: str, start: datetime) -> str:
    """Short id of one calendar occurrence (a series shares its EntryID)."""
    return hashlib.sha256(f"{entry_id}|{start.isoformat()}".encode()).hexdigest()[:8]


def mail_digest(entry_id: str) -> str:
    """Short id of an email: shown to the model in its source name, never the EntryID."""
    return hashlib.sha256(entry_id.encode()).hexdigest()[:8]


def mail_reference(message: MailMessage) -> str:
    """Readable and stable index key; the hash keeps two equal subjects apart."""
    digest = mail_digest(message.entry_id)
    subject = message.subject or "-"
    return f"{MAIL_PREFIX} {message.received:%Y-%m-%d %H:%M} {message.sender} — {subject} #{digest}"


def mail_received(reference: str) -> datetime | None:
    """Reception time written in a source name by `mail_reference`; None if not one."""
    stamp = reference.removeprefix(f"{MAIL_PREFIX} ")[:16]
    try:
        return datetime.strptime(stamp, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def recent_emails(references: Iterable[str], today: date, days: int) -> list[str]:
    """Source names of the emails received in the last `days` days, newest first."""
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time())
    dated = [(received, ref) for ref in references if (received := mail_received(ref))]
    return [ref for received, ref in sorted(dated, reverse=True) if received >= since]


def email_lines(states: Mapping[str, bool], today: date, days: int) -> list[str]:
    """Recent emails for the agent, newest first, each with its read state (`states`:
    source name → unread)."""
    return [
        f"{ref} | {'unread' if states[ref] else 'read'}"
        for ref in recent_emails(states, today, days)
    ]


def mail_document(message: MailMessage) -> ExtractedDocument:
    """Text given to the classification filter and the index: headers, then the body."""
    header = (
        f"Subject: {message.subject}\nFrom: {message.sender}\nTo: {message.recipients}\n"
        f"Date: {message.received:%Y-%m-%d %H:%M}"
    )
    text = unicodedata.normalize("NFC", f"{header}\n\n{message.body[:MAX_BODY_CHARS]}")
    metadata = {
        "subject": message.subject,
        "from": message.sender,
        "categories": message.categories,
    }
    return ExtractedDocument(
        path=Path(MAIL_KIND),
        kind=MAIL_KIND,
        text=text,
        metadata={k: unicodedata.normalize("NFC", v) for k, v in metadata.items() if v},
    )


def mail_fingerprint(document: ExtractedDocument) -> str:
    digest = hashlib.sha256(document.text.encode())
    for key, value in sorted(document.metadata.items()):
        digest.update(f"\n{key}={value}".encode())
    return digest.hexdigest()


def local_time(value: Any) -> datetime:
    """Outlook gives local times that pywin32 marks as UTC: keep the wall-clock value."""
    return datetime(value.year, value.month, value.day, value.hour, value.minute, value.second)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _hresult(error: BaseException) -> int | None:
    """First argument of a pywin32 `com_error`: the HRESULT code."""
    code = error.args[0] if error.args else None
    return code if isinstance(code, int) else None


def find_folder(namespace: Any, name: str) -> Any:
    match name.strip().casefold():
        case "inbox":
            return namespace.GetDefaultFolder(FOLDER_INBOX)
        case "sent":
            return namespace.GetDefaultFolder(FOLDER_SENT)
        case _:
            folder = namespace.GetDefaultFolder(FOLDER_INBOX).Parent  # mailbox root
            for part in (p for p in name.split("/") if p.strip()):
                folder = folder.Folders.Item(part.strip())
            return folder


class OutlookConnector:
    """Emails and calendar events of the default Outlook profile."""

    def __init__(
        self,
        config: OutlookConfig,
        connect: Connect,
        com_errors: tuple[type[BaseException], ...],
        date_format: DateFormat,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._config = config
        self._connect = connect
        self._com_errors = com_errors
        self._date_format = date_format
        self._now = now

    def _namespace(self) -> Any:
        try:
            return self._connect()
        except self._com_errors as exc:
            log.info("outlook.unavailable", extra={"code": type(exc).__name__})
            if _hresult(exc) in NOT_INSTALLED_HRESULTS:
                raise SourceUnavailable("outlook_not_installed") from None
            raise SourceUnavailable("outlook_unavailable") from None

    def messages(self) -> list[MailMessage]:
        """Newest emails of the configured folders, within the age window and the cap."""
        namespace = self._namespace()
        since = self._now() - timedelta(days=self._config.mail_days)
        found: list[MailMessage] = []
        for name in self._config.mail_folders:
            try:
                folder = find_folder(namespace, name)
            except self._com_errors:
                raise SourceUnavailable("outlook_folder", name=name) from None
            found += self._folder_messages(folder, since, self._config.mail_max_items - len(found))
        return found

    def _folder_messages(self, folder: Any, since: datetime, limit: int) -> list[MailMessage]:
        found: list[MailMessage] = []
        if limit <= 0:
            return found
        try:
            items = folder.Items
            items.Sort("[ReceivedTime]", True)  # newest first: stop at the window's edge
            item = items.GetFirst()
        except self._com_errors:
            raise SourceUnavailable("outlook_unavailable") from None
        scanned = 0
        while item is not None and scanned < limit:
            scanned += 1
            try:
                if item.Class == CLASS_MAIL:
                    if local_time(item.ReceivedTime) < since:
                        break
                    message = self._message(item)
                    if message is not None:
                        found.append(message)
            except self._com_errors as exc:  # one unreadable item (e.g. encrypted) is skipped
                log.info("outlook.item_skipped", extra={"code": type(exc).__name__})
            item = items.GetNext()
        return found

    def _message(self, item: Any) -> MailMessage | None:
        if self._config.skip_private and item.Sensitivity in PRIVATE_SENSITIVITIES:
            return None
        return MailMessage(
            entry_id=_text(item.EntryID),
            subject=_text(item.Subject),
            sender=_text(item.SenderName),
            recipients=_text(item.To),
            received=local_time(item.ReceivedTime),
            body=str(item.Body or ""),
            categories=_text(item.Categories),
            unread=bool(item.UnRead),
        )

    def events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        """Occurrences overlapping [start, end), recurring meetings included, by start time."""
        namespace = self._namespace()
        try:
            items = namespace.GetDefaultFolder(FOLDER_CALENDAR).Items
            # Order required by Outlook to expand recurring series: sort, include, restrict.
            items.Sort("[Start]")
            items.IncludeRecurrences = True
            window = (
                f"[Start] < '{self._date_format(end)}' AND [End] > '{self._date_format(start)}'"
            )
            restricted = items.Restrict(window)
            item = restricted.GetFirst()
        except self._com_errors:
            raise SourceUnavailable("outlook_unavailable") from None
        found: list[CalendarEvent] = []
        scanned = 0
        while item is not None and scanned < MAX_EVENTS_SCANNED:
            scanned += 1
            try:
                if item.Class == CLASS_APPOINTMENT:
                    event = self._event(item)
                    if event.start >= end:
                        break
                    if event.end > start:  # checked again: the filter is Outlook's
                        found.append(event)
            except self._com_errors as exc:
                log.info("outlook.item_skipped", extra={"code": type(exc).__name__})
            item = restricted.GetNext()
        return found

    def _event(self, item: Any) -> CalendarEvent:
        start, end = local_time(item.Start), local_time(item.End)
        all_day = bool(item.AllDayEvent)
        # Category names and "Show as" only say what the time is for (focus, leave…); they
        # are read for private items too, whose subject and body stay unread.
        categories = _categories(item.Categories)
        show_as = SHOW_AS.get(int(item.BusyStatus or 0), ShowAs.BUSY)
        if self._config.skip_private and item.Sensitivity in PRIVATE_SENSITIVITIES:
            return CalendarEvent(
                "",
                start,
                end,
                all_day=all_day,
                private=True,
                categories=categories,
                show_as=show_as,
            )
        invitation = int(item.MeetingStatus or 0) == MEETING_RECEIVED
        return CalendarEvent(
            subject=_text(item.Subject),
            start=start,
            end=end,
            location=_text(item.Location),
            all_day=all_day,
            detail=str(item.Body or "")[:MAX_EVENT_DETAIL_CHARS],
            ref=occurrence_ref(_text(item.EntryID), start),
            invitation=invitation,
            organizer=_text(item.Organizer) if invitation else "",
            categories=categories,
            show_as=show_as,
        )


def _categories(value: object) -> tuple[str, ...]:
    """Outlook joins categories with the system list separator ("," or ";")."""
    return tuple(part.strip() for part in re.split(r"[,;]", _text(value)) if part.strip())


def windows_date_format(moment: datetime) -> str:
    """Date and time in the user's Windows short formats, the form Outlook filters expect.

    Outlook reads the dates of a `Restrict` filter with the regional settings, as the
    `Format(date, "ddddd h:nn")` of Microsoft's own examples does.
    """
    if sys.platform != "win32":
        raise SourceUnavailable("outlook_windows_only")
    import ctypes
    from ctypes import wintypes

    class SystemTime(ctypes.Structure):
        _fields_ = [
            (name, wintypes.WORD)
            for name in (
                "year",
                "month",
                "day_of_week",
                "day",
                "hour",
                "minute",
                "second",
                "milliseconds",
            )
        ]

    sunday_first = moment.isoweekday() % 7
    stamp = SystemTime(
        moment.year, moment.month, sunday_first, moment.day, moment.hour, moment.minute, 0, 0
    )
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    date_text = ctypes.create_unicode_buffer(80)
    time_text = ctypes.create_unicode_buffer(80)
    date_short, time_no_seconds = 0x1, 0x2  # DATE_SHORTDATE, TIME_NOSECONDS
    if not kernel32.GetDateFormatEx(
        None, date_short, ctypes.byref(stamp), None, date_text, 80, None
    ) or not kernel32.GetTimeFormatEx(
        None, time_no_seconds, ctypes.byref(stamp), None, time_text, 80
    ):
        raise SourceUnavailable("outlook_unavailable")
    return f"{date_text.value} {time_text.value}"


def connect_outlook() -> Any:
    """MAPI namespace of the running Outlook (started if needed), on the calling thread.

    COM is initialised on each calling thread (UI or worker); it is not uninitialised,
    so no COM proxy is ever released after its apartment ends. Pool threads are reused.
    """
    if sys.platform != "win32":
        raise SourceUnavailable("outlook_windows_only")
    pythoncom = importlib.import_module("pythoncom")
    client = importlib.import_module("win32com.client")
    pythoncom.CoInitialize()
    return client.Dispatch(OUTLOOK_PROG_ID).GetNamespace("MAPI")


def outlook_installed() -> bool:
    """Whether classic Outlook is registered for automation; nothing is started or read.

    The new Outlook registers no COM server, so it counts as not installed (SPEC §17).
    """
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{OUTLOOK_PROG_ID}\CLSID"):
            return True
    except OSError:
        return False


def com_errors() -> tuple[type[BaseException], ...]:
    """pywin32's COM error type, the only failure expected from Outlook calls."""
    if sys.platform != "win32":
        return ()
    error: type[BaseException] = importlib.import_module("pywintypes").com_error
    return (error,)


def outlook_connector(config: OutlookConfig) -> OutlookConnector:
    """The connector on the real Outlook; refused outside Windows (SPEC §17)."""
    if sys.platform != "win32":
        raise SourceUnavailable("outlook_windows_only")
    return OutlookConnector(config, connect_outlook, com_errors(), windows_date_format)
