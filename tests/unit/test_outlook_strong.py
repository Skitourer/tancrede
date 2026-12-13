"""Strong Outlook actions (issue #38) on fake COM objects: preview first, execution only
with the confirmed fingerprint, never a final deletion."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest

from tancrede.adapters.outlook import (
    CLASS_APPOINTMENT,
    FOLDER_CALENDAR,
    FOLDER_INBOX,
    MEETING_RECEIVED,
    occurrence_ref,
)
from tancrede.adapters.outlook_actions import FOLDER_DELETED, FOLDER_DRAFTS, OutlookWriter
from tancrede.adapters.outlook_strong import OutlookStrongWriter
from tancrede.domain.calendar import CalendarEvent
from tancrede.domain.errors import InvalidInput, StaleVersion
from tancrede.domain.proposals import NEW_APPOINTMENT, NEW_MAIL, Action, ActionKind, ProposalState
from tancrede.persistence.draft_repository import DraftRepository
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.services.mail_actions import CONFIG_NAMES, MailActions
from tancrede.services.proposal_service import ProposalService
from tancrede.ui.presenters import describe_proposal
from tancrede.ui.strong_dialog import confirm_label
from tests.helpers_outlook import FakeComError

ALL = frozenset(CONFIG_NAMES)
KNOWN = {"sam.durand@orion.example", "alex.martin@orion.example"}
SOURCE = "outlook: 2027-03-09 10:00 Alex Martin — Orion review #ab12cd34"
NOW = datetime(2027, 3, 9, 9, 0)
MEETING_START = datetime(2027, 3, 11, 14, 0)


@dataclass
class Recipient:
    Address: str
    Type: int = 1
    Name: str = ""
    AddressEntry: Any = None


@dataclass
class Recipients:
    entries: list[Recipient] = field(default_factory=list[Recipient])
    resolved: int = 0

    @property
    def Count(self) -> int:
        return len(self.entries)

    def Item(self, index: int) -> Recipient:
        return self.entries[index - 1]

    def Add(self, address: str) -> Recipient:
        entry = Recipient(address)
        self.entries.append(entry)
        return entry

    def ResolveAll(self) -> bool:
        self.resolved += 1
        return True


@dataclass
class Attachment:
    FileName: str


@dataclass
class Attachments:
    files: list[Attachment] = field(default_factory=list[Attachment])

    @property
    def Count(self) -> int:
        return len(self.files)

    def Item(self, index: int) -> Attachment:
        return self.files[index - 1]


@dataclass
class Folder:
    EntryID: str
    Name: str = ""
    FolderPath: str = ""


DRAFTS = Folder("drafts-folder", "Drafts")


@dataclass
class Item:
    """A mail or appointment; `To`/`CC` strings become recipients, as Outlook does."""

    EntryID: str = ""
    Subject: str = ""
    Body: str = ""
    HTMLBody: str = ""
    BodyFormat: int = 1
    To: str = ""
    CC: str = ""
    SenderName: str = ""
    SenderEmailAddress: str = ""
    ReceivedTime: datetime = datetime(2027, 3, 9, 8, 0)
    LastModificationTime: datetime = datetime(2027, 3, 9, 8, 0)
    Parent: Folder = field(default_factory=lambda: Folder("inbox-folder", "Inbox", r"\\Inbox"))
    Recipients: Recipients = field(default_factory=Recipients)
    Attachments: Attachments = field(default_factory=Attachments)
    Class: int = CLASS_APPOINTMENT
    MeetingStatus: int = 0
    Organizer: str = ""
    Start: datetime = MEETING_START
    End: datetime = datetime(2027, 3, 11, 15, 0)
    Location: str = ""
    Sent: bool = False
    IsRecurring: bool = False
    log: list[str] = field(default_factory=list[str])
    answer: Item | None = None

    def __setattr__(self, name: str, value: Any) -> None:
        super().__setattr__(name, value)
        if name in ("To", "CC") and value:
            kind = 1 if name == "To" else 2
            for address in str(value).split("; "):
                self.Recipients.entries.append(Recipient(address, kind))

    def Save(self) -> None:
        self.log.append("save")
        if not self.EntryID:  # a new item gets its id and lands in Drafts, as in Outlook
            self.EntryID = f"draft-{len(self.log)}-{id(self)}"
            self.Parent = DRAFTS

    def Close(self, mode: int) -> None:
        self.log.append(f"close:{mode}")

    def Send(self) -> None:
        self.log.append("send")
        self.Sent = True

    def Move(self, folder: Folder) -> Item:
        self.log.append(f"move:{folder.EntryID}")
        self.Parent = folder
        return self

    def Delete(self) -> None:
        raise AssertionError("never a final deletion")

    def Reply(self) -> Item:
        reply = Item(Subject="RE: Orion review", Body="> quoted", log=self.log)
        reply.To = "alex.martin@orion.example"
        return reply

    def Forward(self) -> Item:
        return Item(Subject="TR: Orion review", Body="> quoted", log=self.log)

    def Respond(self, code: int, no_ui: bool) -> Item:
        self.log.append(f"respond:{code}:{no_ui}")
        self.answer = Item(log=self.log)
        return self.answer


class Items:
    def __init__(self, items: list[Item]) -> None:
        self.items = items
        self.IncludeRecurrences = False
        self._index = 0

    def Sort(self, _: str) -> None:
        pass

    def Restrict(self, _: str) -> Items:
        return Items(self.items)

    def GetFirst(self) -> Item | None:
        self._index = 0
        return self.GetNext()

    def GetNext(self) -> Item | None:
        if self._index >= len(self.items):
            return None
        self._index += 1
        return self.items[self._index - 1]


@dataclass
class Calendar:
    Items: Items


class Application:
    def __init__(self) -> None:
        self.created: list[Item] = []

    def CreateItem(self, _: int) -> Item:
        item = Item()
        self.created.append(item)
        return item


class Namespace:
    def __init__(self) -> None:
        self.mail = Item(
            EntryID="entry-1",
            Subject="Orion review",
            Body="Agenda attached.",
            SenderName="Alex Martin",
            SenderEmailAddress="alex.martin@orion.example",
        )
        self.invitation = Item(
            EntryID="meeting-1",
            Subject="Orion prototype review",
            MeetingStatus=MEETING_RECEIVED,
            Organizer="Alex Martin",
        )
        self.deleted = Folder("deleted-folder", "Deleted Items")
        self.Application = Application()
        self.events = [self.invitation]

    def GetDefaultFolder(self, number: int) -> Any:
        if number == FOLDER_CALENDAR:
            return Calendar(Items(self.events))
        folders = {FOLDER_INBOX: Folder("inbox-folder"), FOLDER_DELETED: self.deleted}
        return {**folders, FOLDER_DRAFTS: DRAFTS}[number]

    def GetItemFromID(self, entry_id: str) -> Item:
        for item in (self.mail, *self.events, *self.Application.created):
            if entry_id and item.EntryID == entry_id:
                return item
        raise FakeComError(entry_id)


@pytest.fixture
def outlook() -> Namespace:
    return Namespace()


def _calendar_lookup(outlook: Namespace) -> Any:
    """What the calendar service gives for a short id: allowed, non-private events."""

    def find(ref: str) -> CalendarEvent | None:
        for item in outlook.events:
            if occurrence_ref(item.EntryID, item.Start) == ref:
                invitation = item.MeetingStatus == MEETING_RECEIVED
                organizer = item.Organizer if invitation else ""
                return CalendarEvent(
                    item.Subject,
                    item.Start,
                    item.End,
                    ref=ref,
                    invitation=invitation,
                    organizer=organizer,
                )
        return None

    return find


def _service(
    db: sqlite3.Connection, outlook: Namespace, enabled: frozenset[str] = ALL
) -> ProposalService:
    items = MailItemRepository(db)
    items.replace_all({"ab12cd34": ("entry-1", SOURCE)})
    writer = OutlookWriter(lambda: outlook, (FakeComError,))
    strong = OutlookStrongWriter(lambda: outlook, (FakeComError,), str, lambda: NOW)
    mail = MailActions(
        writer,
        items,
        enabled,
        lambda a: a in KNOWN,
        strong,
        frozenset({"orion.example"}),
        drafts=DraftRepository(db),
        event=_calendar_lookup(outlook),
    )
    return ProposalService(db, ProposalRepository(db), ProjectRepository(db), mail)


def _created(outlook: Namespace) -> list[str]:
    return [entry for item in outlook.Application.created for entry in item.log]


def test_send_previews_then_sends_the_confirmed_mail(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    params = {"to": "sam.durand@orion.example; lee@partner.example", "body": "Hello"}
    proposal = service.propose(NEW_MAIL, Action(ActionKind.MAIL_SEND, params))
    with pytest.raises(InvalidInput, match="renforcée"):
        service.confirm(proposal.id)  # never from the plain card
    preview = service.strong_preview(proposal.id)
    assert [r.address for r in preview.recipients] == [
        "sam.durand@orion.example",
        "lee@partner.example",
    ]
    assert [r.address for r in preview.external] == ["lee@partner.example"]
    assert [r.address for r in preview.unknown] == ["lee@partner.example"]
    assert "send" not in _created(outlook)  # previews are discarded, never sent
    assert "close:1" in _created(outlook)
    with pytest.raises(InvalidInput):  # the never-seen address was not ticked
        service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=True)
    sent = outlook.Application.created[-1]
    assert sent.log[-2:] == ["save", "send"]  # saved in Drafts, then sent
    assert service.pending() == []


def test_sending_a_saved_draft_sends_that_draft(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    # Bug: a draft card, then "send it": a second mail was built and sent, the draft
    # stayed in Drafts.
    service = _service(memory_db, outlook)
    params = {"to": "sam.durand@orion.example", "subject": "Orion", "body": "Hello"}
    draft = service.propose(NEW_MAIL, Action(ActionKind.MAIL_DRAFT, params))
    assert service.confirm(draft.id).applied
    [saved] = outlook.Application.created
    assert saved.Parent is DRAFTS and not saved.Sent

    saved.Body = "Hello, edited in Outlook"  # the preview shows the draft as it is now
    proposal = service.propose(NEW_MAIL, Action(ActionKind.MAIL_SEND, params))
    preview = service.strong_preview(proposal.id)
    assert preview.body == "Hello, edited in Outlook"
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert outlook.Application.created == [saved]  # no second mail
    assert saved.Sent and saved.log[-2:] == ["save", "send"]

    again = service.propose(NEW_MAIL, Action(ActionKind.MAIL_SEND, params))
    service.strong_preview(again.id)
    assert len(outlook.Application.created) == 2  # sent drafts are not reused


def test_a_changed_preview_needs_a_new_confirmation(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    proposal = service.propose(
        "mail:ab12cd34", Action(ActionKind.MAIL_SEND, {"mode": "reply", "body": "Thanks"})
    )
    preview = service.strong_preview(proposal.id)
    assert preview.subject == "RE: Orion review"
    with pytest.raises(StaleVersion):
        service.confirm_strong(proposal.id, "another fingerprint", accepted_unknown=True)
    assert "send" not in outlook.mail.log
    assert [p.state for p in service.pending()] == [ProposalState.PENDING]
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert outlook.mail.log[-2:] == ["save", "send"]


def test_delete_moves_to_deleted_items_never_for_good(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    proposal = service.propose("mail:ab12cd34", Action(ActionKind.MAIL_DELETE, {}))
    preview = service.strong_preview(proposal.id)
    assert ("sender", "Alex Martin <alex.martin@orion.example>") in preview.details
    outlook.mail.LastModificationTime = datetime(2027, 3, 9, 9, 30)  # changed meanwhile
    with pytest.raises(StaleVersion):
        service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert outlook.mail.log == []
    preview = service.strong_preview(proposal.id)
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert outlook.mail.log == ["move:deleted-folder"]
    again = service.propose("mail:ab12cd34", Action(ActionKind.MAIL_DELETE, {}))
    with pytest.raises(InvalidInput, match="définitif"):
        service.strong_preview(again.id)


def test_invitations_are_sent_only_after_confirmation(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    params = {
        "title": "Orion check-in",
        "start": "2027-03-12T10:00",
        "attendees": "sam.durand@orion.example",
    }
    proposal = service.propose(NEW_APPOINTMENT, Action(ActionKind.MEETING_INVITE, params))
    preview = service.strong_preview(proposal.id)
    assert ("start", "2027-03-12 10:00") in preview.details
    assert not preview.unknown and not preview.external
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    invitation = outlook.Application.created[-1]
    assert invitation.MeetingStatus == 1 and invitation.log[-2:] == ["save", "send"]


def test_answer_an_invitation_received(memory_db: sqlite3.Connection, outlook: Namespace) -> None:
    service = _service(memory_db, outlook)
    ref = occurrence_ref("meeting-1", MEETING_START)
    proposal = service.propose(
        f"event:{ref}", Action(ActionKind.MEETING_RESPOND, {"response": "accept"})
    )
    # Bug: the card showed the invitation's short id, meant for the tools only.
    card = describe_proposal(proposal, lambda _: None, lambda _: None)
    assert "Orion prototype review" in card and "Alex Martin" in card and ref not in card
    assert "11/03/2027" in card and "14:00" in card
    with pytest.raises(InvalidInput):  # an event the calendar does not list gets no card
        service.propose(
            "event:00000000", Action(ActionKind.MEETING_RESPOND, {"response": "accept"})
        )
    preview = service.strong_preview(proposal.id)
    assert ("organizer", "Alex Martin") in preview.details and not preview.recipients
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert outlook.invitation.log == ["respond:3:True", "send"]
    outlook.invitation.MeetingStatus = 0
    own = service.propose(
        f"event:{ref}", Action(ActionKind.MEETING_RESPOND, {"response": "decline"})
    )
    with pytest.raises(InvalidInput):
        service.strong_preview(own.id)
    with pytest.raises(InvalidInput):
        service.propose(f"event:{ref}", Action(ActionKind.MEETING_RESPOND, {"response": "maybe"}))


def test_strong_actions_off_are_refused(memory_db: sqlite3.Connection, outlook: Namespace) -> None:
    service = _service(memory_db, outlook, frozenset({"read_state", "draft"}))
    for target, kind in (
        ("mail:ab12cd34", ActionKind.MAIL_SEND),
        ("mail:ab12cd34", ActionKind.MAIL_DELETE),
        (NEW_APPOINTMENT, ActionKind.MEETING_INVITE),
    ):
        with pytest.raises(InvalidInput):
            service.propose(target, Action(kind, {"mode": "reply", "body": "x"}))
    items = MailItemRepository(memory_db)
    writer = OutlookWriter(lambda: outlook, (FakeComError,))
    without = MailActions(writer, items, ALL, lambda _: True)  # no strong writer: none on
    assert ActionKind.MAIL_SEND not in without.enabled


def test_agent_knows_what_it_cannot_do_and_which_cards_wait(
    tmp_path: Any, outlook: Namespace
) -> None:
    # Bug: with no tool to delete an appointment, the agent said it "launched" the
    # deletion; "yes" and "go" in the chat were taken as confirmations.
    from tests.helpers_agent import ScriptedGateway, build_agent, say
    from tests.helpers_app import open_app, write_config

    home = tmp_path / "home"
    write_config(home)
    ctx = open_app(home)
    try:
        call: tuple[str, dict[str, object]] = (
            "propose_send",
            {"to": "sam.durand@orion.example", "subject": "Orion", "body": "Hello"},
        )
        model = ScriptedGateway([say("Je propose d'envoyer.", call), say("Cliquez sur Envoyer.")])
        agent = build_agent(ctx, model, _service(ctx.database, outlook))
        [card] = agent.turn("Écris à Sam : Hello").cards
        agent.turn("go")
        system = model.calls[0].system or ""
        assert "confirms nothing" in system and "calendar event" in system
        assert "You cannot send" not in system  # sending is offered, through a card
        waiting = model.calls[-1].prompt.split("Cards waiting for the person's click")[1]
        assert "mail_send" in waiting and "sam.durand@orion.example" in waiting

        agent.decide(card, accept=False)
        plain = ScriptedGateway([say("Bonjour.")])
        build_agent(ctx, plain).turn("Bonjour")
        assert "You cannot send messages" in (plain.calls[0].system or "")
        assert "Cards waiting" not in plain.calls[0].prompt
    finally:
        ctx.close()


def _event_card(service: ProposalService, item: Item) -> Any:
    target = f"event:{occurrence_ref(item.EntryID, item.Start)}"
    return service.propose(target, Action(ActionKind.EVENT_DELETE, {}))


def test_delete_an_appointment_to_deleted_items(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    appointment = Item(EntryID="appointment-1", Subject="Test", Start=MEETING_START)
    outlook.events.append(appointment)
    service = _service(memory_db, outlook)
    proposal = _event_card(service, appointment)
    card = describe_proposal(proposal, lambda _: None, lambda _: None)
    assert "« Test » le 11/03/2027 à 14:00" in card and "#" not in card
    assert appointment.log == []  # a card only
    preview = service.strong_preview(proposal.id)
    assert ("effect", "delete") in preview.details and not preview.recipients
    assert confirm_label(preview) == "Mettre à la corbeille"
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert appointment.log == ["move:deleted-folder"]  # never deleted for good


def test_delete_an_own_meeting_cancels_it_for_the_attendees(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    meeting = Item(EntryID="meeting-own", Subject="Orion sync", MeetingStatus=1)
    meeting.To = "sam.durand@orion.example"
    outlook.events.append(meeting)
    service = _service(memory_db, outlook)
    proposal = _event_card(service, meeting)
    preview = service.strong_preview(proposal.id)
    assert ("effect", "cancel") in preview.details
    assert [r.address for r in preview.recipients] == ["sam.durand@orion.example"]
    assert confirm_label(preview) == "Envoyer l'annulation à 1 personne(s)"  # not "Annuler"
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert meeting.MeetingStatus == 5  # olMeetingCanceled: the attendees are told
    assert meeting.log == ["send", "move:deleted-folder"]


def test_delete_an_invitation_received_declines_it(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    service = _service(memory_db, outlook)
    proposal = _event_card(service, outlook.invitation)
    preview = service.strong_preview(proposal.id)
    assert ("effect", "decline") in preview.details
    assert ("organizer", "Alex Martin") in preview.details
    service.confirm_strong(proposal.id, preview.fingerprint, accepted_unknown=False)
    assert outlook.invitation.log == ["respond:4:True", "send", "move:deleted-folder"]


def test_recurring_events_and_unlisted_ones_are_refused(
    memory_db: sqlite3.Connection, outlook: Namespace
) -> None:
    weekly = Item(EntryID="weekly-1", Subject="Weekly", IsRecurring=True)
    outlook.events.append(weekly)
    service = _service(memory_db, outlook)
    proposal = _event_card(service, weekly)
    with pytest.raises(InvalidInput, match="série"):
        service.strong_preview(proposal.id)
    assert weekly.log == []
    with pytest.raises(InvalidInput):
        service.propose("event:00000000", Action(ActionKind.EVENT_DELETE, {}))
    off = _service(memory_db, outlook, ALL - {"delete_event"})
    with pytest.raises(InvalidInput):
        _event_card(off, weekly)


def test_a_refused_card_is_told_to_the_model_which_can_fix_it(
    tmp_path: Any, outlook: Namespace
) -> None:
    # Bug: "supprime-la" gave no card and no reason: the model passed the subject instead
    # of the event's #id, and the refused card was dropped silently after the turn.
    from tests.helpers_agent import ScriptedGateway, build_agent, say
    from tests.helpers_app import open_app, write_config

    home = tmp_path / "home"
    write_config(home)
    ctx = open_app(home)
    try:
        ref = occurrence_ref("meeting-1", MEETING_START)
        model = ScriptedGateway(
            [
                say("Je propose.", ("propose_delete_event", {"event": "Test"})),
                say("Voici la carte.", ("propose_delete_event", {"event": f"#{ref}"})),
            ]
        )
        service = _service(ctx.database, outlook)
        agent = build_agent(ctx, model, service)
        reply = agent.turn("Supprime la réunion")
        assert "card refused" in model.calls[1].prompt and "list_events" in model.calls[1].prompt
        [card] = reply.cards
        assert card.proposal is not None and card.proposal.target == f"event:{ref}"
        assert len(service.pending()) == 1  # the refused try left nothing behind

        offline = ScriptedGateway(
            [
                say("Je propose.", ("propose_mail_move", {"mail": "x", "folder": "Orion"})),
                say("Ok."),
            ]
        )
        build_agent(ctx, offline).turn("Range le mail")  # Outlook actions not offered here
        assert "not available" in offline.calls[1].prompt
    finally:
        ctx.close()
