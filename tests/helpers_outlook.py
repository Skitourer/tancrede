"""Fake Outlook COM objects (no Windows, no Outlook): the few members Tancrède reads."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from tancrede.adapters.outlook import (
    CLASS_APPOINTMENT,
    CLASS_MAIL,
    FOLDER_CALENDAR,
    FOLDER_INBOX,
    FOLDER_SENT,
    OutlookConnector,
)
from tancrede.config.settings import OutlookConfig

NOW = datetime(2027, 3, 10, 9, 30)


class FakeComError(Exception):
    """Stands for `pywintypes.com_error`."""


@dataclass
class FakeMail:
    EntryID: str
    Subject: str
    ReceivedTime: datetime
    Body: str = "Fictitious body."
    SenderName: str = "Alex Martin"
    To: str = "Sam Durand"
    Categories: str = ""
    Sensitivity: int = 0
    Class: int = CLASS_MAIL
    UnRead: bool = False


@dataclass
class FakeAppointment:
    Subject: str
    Start: datetime
    End: datetime
    Location: str = ""
    Body: str = ""
    AllDayEvent: bool = False
    Sensitivity: int = 0
    Class: int = CLASS_APPOINTMENT
    EntryID: str = ""
    MeetingStatus: int = 0
    Categories: str = ""
    BusyStatus: int = 2
    Organizer: str = ""


class BrokenMail:
    """An item whose properties cannot be read (an encrypted email, for instance)."""

    Class = CLASS_MAIL
    ReceivedTime = NOW

    def __getattr__(self, name: str) -> Any:
        raise FakeComError(name)


class FakeItems:
    def __init__(self, items: list[Any]) -> None:
        self._items = list(items)
        self._cursor = 0
        self.IncludeRecurrences = False
        self.filters: list[str] = []

    def Sort(self, field: str, descending: bool = False) -> None:
        name = field.strip("[]")
        self._items.sort(key=lambda item: getattr(item, name, datetime.min), reverse=descending)

    def Restrict(self, query: str) -> FakeItems:
        self.filters.append(query)
        return self  # Outlook's own filtering is not simulated: the connector checks again

    def GetFirst(self) -> Any:
        self._cursor = 0
        return self.GetNext()

    def GetNext(self) -> Any:
        if self._cursor >= len(self._items):
            return None
        self._cursor += 1
        return self._items[self._cursor - 1]


class FakeFolders:
    def __init__(self, children: dict[str, FakeFolder]) -> None:
        self._children = children

    def Item(self, name: str) -> FakeFolder:
        if name not in self._children:
            raise FakeComError("not found")
        return self._children[name]


@dataclass
class FakeFolder:
    items: list[Any] = field(default_factory=list[Any])
    children: dict[str, FakeFolder] = field(default_factory=dict[str, "FakeFolder"])
    Parent: Any = None

    def __post_init__(self) -> None:
        self.Items = FakeItems(self.items)
        self.Folders = FakeFolders(self.children)


class FakeNamespace:
    def __init__(
        self,
        inbox: list[Any] | None = None,
        sent: list[Any] | None = None,
        calendar: list[Any] | None = None,
        root_children: dict[str, FakeFolder] | None = None,
    ) -> None:
        root = FakeFolder(children=root_children or {})
        self.folders = {
            FOLDER_INBOX: FakeFolder(inbox or [], Parent=root),
            FOLDER_SENT: FakeFolder(sent or [], Parent=root),
            FOLDER_CALENDAR: FakeFolder(calendar or [], Parent=root),
        }

    def GetDefaultFolder(self, number: int) -> FakeFolder:
        return self.folders[number]


def iso_date(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M")


def connector(
    namespace: FakeNamespace | None, connect: Callable[[], Any] | None = None, **config: Any
) -> OutlookConnector:
    """`namespace=None`: Outlook does not answer; `connect` replaces the connection."""

    def answer() -> FakeNamespace:
        if namespace is None:
            raise FakeComError("Outlook.Application")
        return namespace

    return OutlookConnector(
        OutlookConfig(enabled=True, **config),
        connect or answer,
        (FakeComError,),
        iso_date,
        lambda: NOW,
    )
