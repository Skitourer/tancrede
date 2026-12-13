"""Reversible Outlook actions (issue #37) on fake COM objects: cards, confirmation,
version check, and nothing that sends, deletes or invites."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest

from tancrede.adapters.outlook import FOLDER_INBOX
from tancrede.adapters.outlook_actions import (
    FOLDER_DELETED,
    FORMAT_HTML,
    ITEM_APPOINTMENT,
    ITEM_MAIL,
    OutlookWriter,
)
from tancrede.domain.errors import InvalidInput, SourceUnavailable
from tancrede.domain.proposals import (
    NEW_APPOINTMENT,
    NEW_MAIL,
    Action,
    ActionKind,
    ProposalState,
)
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.services.mail_actions import CONFIG_NAMES, MailActions
from tancrede.services.proposal_service import ProposalService
from tancrede.ui.presenters import describe_proposal
from tests.helpers_outlook import FakeComError

ALL = frozenset(CONFIG_NAMES)
KNOWN = {"sam.durand@orion.example"}
SOURCE = "outlook: 2027-03-09 10:00 Alex Martin — Orion review #ab12cd34"


class Forbidden(AssertionError):
    """Raised by any member that would send, delete or answer."""


@dataclass
class Item:
    EntryID: str = ""
    LastModificationTime: datetime = datetime(2027, 3, 9, 10, 0)
    UnRead: bool = True
    To: str = ""
    CC: str = ""
    Subject: str = ""
    Body: str = ""
    HTMLBody: str = ""
    BodyFormat: int = 1
    Location: str = ""
    Start: datetime | None = None
    End: datetime | None = None
    saved: int = 0
    moved_to: Any = None
    created: list[Item] = field(default_factory=list["Item"])

    def Save(self) -> None:
        self.saved += 1

    def Move(self, folder: Any) -> Item:
        self.moved_to = folder
        return self

    def _new(self, **fields: Any) -> Item:
        item = Item(**fields)
        self.created.append(item)
        return item

    def Reply(self) -> Item:
        return self._new(To="Alex Martin", Subject="RE: Orion", Body="> quoted")

    def ReplyAll(self) -> Item:
        return self._new(To="Alex Martin; Sam Durand", Subject="RE: Orion", Body="> quoted")

    def Forward(self) -> Item:
        html = "<html><body class='x'><p>quoted</p></body></html>"
        return self._new(Subject="TR: Orion", BodyFormat=FORMAT_HTML, HTMLBody=html)

    def Send(self) -> None:
        raise Forbidden("Send")

    def Delete(self) -> None:
        raise Forbidden("Delete")

    def Respond(self, *_: Any) -> None:
        raise Forbidden("Respond")


@dataclass
class Folder:
    EntryID: str
    children: dict[str, Folder] = field(default_factory=dict[str, "Folder"])
    Parent: Any = None

    @property
    def Folders(self) -> Folder:
        return self

    def Item(self, name: str) -> Folder:
        if name not in self.children:
            raise FakeComError(name)
        return self.children[name]


class Application:
    def __init__(self) -> None:
        self.created: list[tuple[int, Item]] = []

    def CreateItem(self, kind: int) -> Item:
        item = Item()
        self.created.append((kind, item))
        return item


class Namespace:
    def __init__(self) -> None:
        self.mail = Item(EntryID="entry-1")
        self.deleted = Folder("deleted-folder")
        self.archive = Folder("archive-folder")
        root = Folder("root", {"Archive": self.archive, "Éléments supprimés": self.deleted})
        self.inbox = Folder("inbox-folder", Parent=root)
        self.Application = Application()

    def GetDefaultFolder(self, number: int) -> Folder:
        return {FOLDER_INBOX: self.inbox, FOLDER_DELETED: self.deleted}[number]

    def GetItemFromID(self, entry_id: str) -> Item:
        if entry_id != self.mail.EntryID:
            raise FakeComError(entry_id)
        return self.mail


@pytest.fixture
def outlook() -> Namespace:
    return Namespace()


def _service(
    db: sqlite3.Connection, outlook: Namespace, enabled: frozenset[str] = ALL
) -> ProposalService:
    items = MailItemRepository(db)
    items.replace_all({"ab12cd34": ("entry-1", SOURCE)})
    writer = OutlookWriter(lambda: outlook, (FakeComError,))
    mail = MailActions(writer, items, enabled, lambda address: address in KNOWN)
    return ProposalService(db, ProposalRepository(db), ProjectRepository(db), mail)


def _confirm(service: ProposalService, target: str, kind: ActionKind, **params: Any) -> None:
    proposal = service.propose(target, Action(kind, params))
    assert service.confirm(proposal.id).applied


def test_mark_read_only_after_confirmation(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    proposal = service.propose("mail:ab12cd34", Action(ActionKind.MAIL_READ, {"read": True}))
    text = describe_proposal(proposal, lambda _: None, lambda _: None)
    assert "Orion review" in text and outlook.mail.UnRead  # nothing done yet
    service.reject(proposal.id)
    assert outlook.mail.UnRead and outlook.mail.saved == 0
    _confirm(service, "mail:ab12cd34", ActionKind.MAIL_READ, read=True)
    assert not outlook.mail.UnRead and outlook.mail.saved == 1


def test_a_confirmed_action_makes_the_emails_read_again(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    # Marked read in Outlook, an email must not stay "unread" for the agent until the
    # next 5-minute read.
    items = MailItemRepository(memory_db)
    items.replace_all({"ab12cd34": ("entry-1", SOURCE)})
    changes: list[str] = []
    mail = MailActions(
        OutlookWriter(lambda: outlook, (FakeComError,)),
        items,
        ALL,
        lambda address: address in KNOWN,
        changed=lambda: changes.append("read again"),
    )
    service = ProposalService(
        memory_db, ProposalRepository(memory_db), ProjectRepository(memory_db), mail
    )
    proposal = service.propose("mail:ab12cd34", Action(ActionKind.MAIL_READ, {"read": True}))
    service.reject(proposal.id)
    assert changes == []
    _confirm(service, "mail:ab12cd34", ActionKind.MAIL_READ, read=True)
    assert changes == ["read again"]


def test_changed_email_blocks_the_write(memory_db: sqlite3.Connection, outlook: Namespace) -> None:
    service = _service(memory_db, outlook)
    proposal = service.propose("mail:ab12cd34", Action(ActionKind.MAIL_READ, {"read": True}))
    outlook.mail.LastModificationTime = datetime(2027, 3, 10, 8, 0)  # changed in Outlook
    result = service.confirm(proposal.id)
    assert not result.applied and result.proposal.state is ProposalState.STALE
    assert result.replacement is not None and outlook.mail.UnRead
    outlook.mail.EntryID = "moved"  # gone: no new proposal
    assert service.confirm(result.replacement.id).replacement is None


def test_move_to_a_folder_but_never_to_deleted_items(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    _confirm(service, "mail:ab12cd34", ActionKind.MAIL_MOVE, folder="Archive")
    assert outlook.mail.moved_to is outlook.archive
    with pytest.raises(InvalidInput, match="supprim"):
        service.propose("mail:ab12cd34", Action(ActionKind.MAIL_MOVE, {"folder": "Corbeille"}))
    writer = OutlookWriter(lambda: outlook, (FakeComError,))
    with pytest.raises(InvalidInput):  # any name: the real folder is compared
        writer.move("entry-1", "Éléments supprimés")


def test_drafts_are_saved_never_sent(memory_db: sqlite3.Connection, outlook: Namespace) -> None:
    service = _service(memory_db, outlook)
    _confirm(
        service,
        NEW_MAIL,
        ActionKind.MAIL_DRAFT,
        to="sam.durand@orion.example",
        subject="Orion",
        body="Bonjour,\nvoici le point.",
    )
    kind, draft = outlook.Application.created[0]
    assert kind == ITEM_MAIL and draft.saved == 1
    assert (draft.To, draft.Subject, draft.Body) == (
        "sam.durand@orion.example",
        "Orion",
        "Bonjour,\nvoici le point.",
    )
    _confirm(service, "mail:ab12cd34", ActionKind.MAIL_DRAFT, mode="reply", body="Merci.")
    reply = outlook.mail.created[0]
    assert reply.Body == "Merci.\n\n> quoted" and reply.To == "Alex Martin"
    _confirm(
        service,
        "mail:ab12cd34",
        ActionKind.MAIL_DRAFT,
        mode="forward",
        to="sam.durand@orion.example",
        body="Pour info <b>",
    )
    forward = outlook.mail.created[1]
    assert "<body class='x'><p>Pour info &lt;b&gt;</p><p>quoted" in forward.HTMLBody
    # Every draft was only saved: a Send call would have raised.


def test_unknown_recipient_is_flagged_on_the_card(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    action = Action(
        ActionKind.MAIL_DRAFT,
        {"to": "sam.durand@orion.example; x@elsewhere.example", "body": "Hello"},
    )
    proposal = service.propose(NEW_MAIL, action)
    assert proposal.action.params["unknown"] == ["x@elsewhere.example"]
    text = describe_proposal(proposal, lambda _: None, lambda _: None)
    assert "jamais vue" in text and "x@elsewhere.example" in text and "jamais envoyé" in text


def test_appointments_without_attendees_only(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    _confirm(
        service,
        NEW_APPOINTMENT,
        ActionKind.APPOINTMENT,
        title="Préparer la revue Orion",
        start="2027-03-12T14:00",
        minutes=90,
    )
    kind, item = outlook.Application.created[0]
    assert kind == ITEM_APPOINTMENT and item.saved == 1
    assert (item.Start, item.End) == (datetime(2027, 3, 12, 14), datetime(2027, 3, 12, 15, 30))
    for key in ("attendees", "to"):
        params = {"title": "Revue", "start": "2027-03-12T14:00", key: "sam.durand@orion.example"}
        with pytest.raises(InvalidInput, match="invitation"):
            service.propose(NEW_APPOINTMENT, Action(ActionKind.APPOINTMENT, params))


def test_actions_off_are_refused(memory_db: sqlite3.Connection, outlook: Namespace) -> None:
    service = _service(memory_db, outlook, frozenset({"read_state"}))
    assert service.outlook_actions == {ActionKind.MAIL_READ}
    with pytest.raises(InvalidInput, match="outlook.actions"):
        service.propose("mail:ab12cd34", Action(ActionKind.MAIL_MOVE, {"folder": "Archive"}))
    plain = ProposalService(memory_db, ProposalRepository(memory_db), ProjectRepository(memory_db))
    with pytest.raises(InvalidInput):
        plain.propose("mail:ab12cd34", Action(ActionKind.MAIL_READ, {"read": True}))
    assert plain.outlook_actions == frozenset()


@pytest.mark.parametrize(
    ("target", "params"),
    [
        ("mail:ffffffff", {"read": True}),  # not an indexed email (or an excluded one)
        ("mail:new", {"read": True}),
    ],
)
def test_unknown_emails_get_no_card(
    memory_db: sqlite3.Connection, outlook: Namespace, target: str, params: dict[str, Any]
) -> None:
    with pytest.raises(InvalidInput):
        _service(memory_db, outlook).propose(target, Action(ActionKind.MAIL_READ, params))


@pytest.mark.parametrize(
    "params",
    [
        {"mode": "reply", "to": "sam.durand@orion.example", "body": "x"},
        {"mode": "new", "body": "no recipient"},
        {"mode": "new", "to": "not an address", "body": "x"},
        {"mode": "shout", "to": "sam.durand@orion.example", "body": "x"},
        {"mode": "new", "to": "sam.durand@orion.example", "body": " "},
    ],
)
def test_invalid_drafts_are_refused(
    memory_db: sqlite3.Connection, outlook: Namespace, params: dict[str, Any]
) -> None:
    target = "mail:ab12cd34" if params["mode"] == "reply" else NEW_MAIL
    with pytest.raises(InvalidInput):
        _service(memory_db, outlook).propose(target, Action(ActionKind.MAIL_DRAFT, params))


def test_outlook_not_answering_applies_nothing(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    proposal = service.propose("mail:ab12cd34", Action(ActionKind.MAIL_READ, {"read": True}))
    outlook.mail.EntryID = "elsewhere"  # Outlook cannot find it any more
    assert not service.confirm(proposal.id).applied and outlook.mail.UnRead

    def broken() -> Any:
        raise FakeComError("Outlook.Application")

    with pytest.raises(SourceUnavailable):
        OutlookWriter(broken, (FakeComError,)).set_read("entry-1", True)


def test_writer_code_never_calls_send_delete_or_respond() -> None:
    from pathlib import Path

    import tancrede.adapters.outlook_actions as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
    body = code.split('"""', 2)[2]  # after the module docstring
    for member in (".Send", ".Delete", ".Respond", "Recipients"):
        assert member not in body


def test_only_the_strong_writer_sends_or_responds() -> None:
    from pathlib import Path

    import tancrede

    root = Path(tancrede.__file__).parent
    offenders = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if path.name != "outlook_strong.py"
        and any(m in path.read_text(encoding="utf-8") for m in (".Send(", ".Respond(", ".Delete("))
    ]
    assert offenders == []


def test_agent_card_then_confirmation(tmp_path: Any, outlook: Namespace) -> None:
    from tests.helpers_agent import ScriptedGateway, build_agent, say
    from tests.helpers_app import open_app, write_config

    home = tmp_path / "home"
    write_config(home)
    ctx = open_app(home)
    try:
        service = _service(ctx.database, outlook)
        call: tuple[str, dict[str, object]] = ("propose_mail_read", {"mail": SOURCE, "state": "lu"})
        answer = say("Je propose de le marquer comme lu.", call)
        model = ScriptedGateway([answer])
        agent = build_agent(ctx, model, service)
        [card] = agent.turn("Marque l'e-mail de la revue comme lu").cards
        assert "propose_mail_read" in (model.calls[0].system or "")
        assert outlook.mail.UnRead  # a card only
        agent.decide(card, accept=True)
        assert not outlook.mail.UnRead
    finally:
        ctx.close()
