"""Outlook connector end to end on fake COM objects: index, daily brief, agent tool."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from typing import Any

import pytest

from tancrede.adapters.outlook import (
    MAIL_KIND,
    MAIL_PREFIX,
    email_lines,
    mail_digest,
    recent_emails,
)
from tancrede.adapters.sources import LocalFolderRepository
from tancrede.config.settings import LabelRule
from tancrede.domain.errors import InvalidInput
from tancrede.domain.proposals import ActionKind
from tancrede.persistence.index_repository import IndexRepository
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.persistence.pseudonym_repository import PseudonymRepository
from tancrede.policy.allowed_folders import AllowedFolders
from tancrede.policy.classification import ClassificationFilter
from tancrede.policy.pseudonyms import Pseudonymizer
from tancrede.services.agent_service import mail_target
from tancrede.services.agent_tools import (
    ReadTools,
    ToolCall,
    available_tools,
    check_call,
    event_line,
)
from tancrede.services.calendar_service import CalendarService
from tancrede.services.index_service import MAIL_REFRESH_SECONDS, IndexService
from tancrede.services.project_service import ProjectService
from tancrede.services.search_service import SearchService
from tancrede.services.workload_service import WorkloadService
from tancrede.ui.presenters import brief_html
from tests.helpers_outlook import NOW, FakeAppointment, FakeMail, FakeNamespace, connector

FILTER = ClassificationFilter([LabelRule(name="FICTIVE-SECRET")])
TODAY = NOW.date()
MIDNIGHT = datetime.combine(TODAY, datetime.min.time())


def _mail(number: int, body: str) -> FakeMail:
    return FakeMail(f"id-{number}", f"Orion {number}", NOW - timedelta(days=number), body)


@pytest.fixture
def repo(memory_db: sqlite3.Connection) -> IndexRepository:
    return IndexRepository(memory_db)


def _index(repo: IndexRepository, folder: Path, mailbox: Any) -> IndexService:
    return IndexService(LocalFolderRepository(AllowedFolders([folder])), FILTER, repo, mailbox)


def test_t_outlook_01_emails_indexed_through_the_classification_filter(
    repo: IndexRepository, tmp_path: Path
) -> None:
    (tmp_path / "plan.md").write_text("Orion plan, nothing about mail.", encoding="utf-8")
    inbox = [
        _mail(1, "The prototype review moves to Thursday."),
        _mail(2, "FICTIVE-SECRET budget figures for Helios."),
    ]
    namespace = FakeNamespace(inbox=inbox)
    report = _index(repo, tmp_path, connector(namespace)).refresh()
    assert (report.indexed, report.excluded, report.emails) == (2, 1, 1)  # file + one email
    hits = repo.search("prototype")
    assert len(hits) == 1 and hits[0].path_ref.startswith(MAIL_PREFIX)
    assert repo.search("Helios") == []  # T-CLS: no trace of the labelled email

    again = _index(repo, tmp_path, connector(namespace)).refresh()
    assert (again.indexed, again.unchanged, again.emails) == (0, 2, 1)


def test_t_outlook_02_emails_leave_the_index(repo: IndexRepository, tmp_path: Path) -> None:
    namespace = FakeNamespace(inbox=[_mail(1, "First prototype note."), _mail(2, "Second one.")])
    _index(repo, tmp_path, connector(namespace)).refresh()
    assert len(repo.known_paths(MAIL_KIND)) == 2

    gone = FakeNamespace(inbox=[_mail(1, "First prototype note.")])
    report = _index(repo, tmp_path, connector(gone)).refresh()
    assert report.removed == 1 and len(repo.known_paths(MAIL_KIND)) == 1

    closed = _index(repo, tmp_path, connector(None)).refresh()  # Outlook does not answer
    assert closed.mail_unavailable and len(repo.known_paths(MAIL_KIND)) == 1

    off = _index(repo, tmp_path, None).refresh()  # connector turned off
    assert off.removed == 1 and repo.known_paths(MAIL_KIND) == set()


def test_file_refresh_keeps_emails(repo: IndexRepository, tmp_path: Path) -> None:
    (tmp_path / "plan.md").write_text("Orion plan.", encoding="utf-8")
    namespace = FakeNamespace(inbox=[_mail(1, "Prototype note.")])
    _index(repo, tmp_path, connector(namespace)).refresh()
    (tmp_path / "plan.md").unlink()
    report = _index(repo, tmp_path, connector(namespace)).refresh()
    assert report.removed == 1 and len(repo.known_paths(MAIL_KIND)) == 1


def test_emails_read_from_outlook_when_the_agent_asks(
    repo: IndexRepository, tmp_path: Path
) -> None:
    # Bug: the agent saw no email until the person ran `tancrede index` in a terminal.
    mailbox = [FakeNamespace(inbox=[_mail(1, "Review on Thursday.")])]
    seconds = [0.0]
    index = IndexService(
        LocalFolderRepository(AllowedFolders([tmp_path])),
        FILTER,
        repo,
        connector(None, connect=lambda: mailbox[0]),
        clock=lambda: seconds[0],
    )
    assert len(index.current_emails()) == 1

    mailbox[0] = FakeNamespace(  # new emails, still classified on the way in
        inbox=[_mail(1, "Review on Thursday."), _mail(2, "FICTIVE-SECRET."), _mail(3, "Agenda.")]
    )
    seconds[0] = MAIL_REFRESH_SECONDS - 1  # read a moment ago: Outlook is left alone
    assert len(index.current_emails()) == 1
    seconds[0] = MAIL_REFRESH_SECONDS
    assert len(index.current_emails()) == 2


def test_search_reads_stale_emails_again(repo: IndexRepository, tmp_path: Path) -> None:
    # Bug: a search alone used the emails of the last read, so it missed a new email
    # that `list_emails` would have shown (GAPS, "Email refresh").
    mailbox = [FakeNamespace(inbox=[_mail(1, "Review on Thursday.")])]
    seconds = [0.0]
    index = IndexService(
        LocalFolderRepository(AllowedFolders([tmp_path])),
        FILTER,
        repo,
        connector(None, connect=lambda: mailbox[0]),
        clock=lambda: seconds[0],
    )
    search = SearchService(repo, before_search=index.current_emails)
    assert search.search("budget workshop") == []

    mailbox[0] = FakeNamespace(
        inbox=[
            _mail(1, "Review on Thursday."),
            _mail(2, "Budget workshop FICTIVE-SECRET."),
            _mail(3, "Budget workshop moved to Friday."),
        ]
    )
    seconds[0] = MAIL_REFRESH_SECONDS - 1  # read a moment ago: Outlook is left alone
    assert search.search("budget workshop") == []
    seconds[0] = MAIL_REFRESH_SECONDS
    found = search.search("budget workshop")
    assert len(found) == 1 and found[0].text.endswith("Budget workshop moved to Friday.")


def test_emails_kept_when_outlook_does_not_answer(repo: IndexRepository, tmp_path: Path) -> None:
    _index(repo, tmp_path, connector(FakeNamespace(inbox=[_mail(1, "Note.")]))).refresh()
    assert len(_index(repo, tmp_path, connector(None)).current_emails()) == 1


def _calendar() -> FakeNamespace:
    return FakeNamespace(
        calendar=[
            FakeAppointment(
                "Orion review",
                MIDNIGHT + timedelta(hours=14),
                MIDNIGHT + timedelta(hours=15),
                "Room 2",
            ),
            FakeAppointment(
                "FICTIVE-SECRET board",
                MIDNIGHT + timedelta(hours=10),
                MIDNIGHT + timedelta(hours=11),
            ),
            FakeAppointment(
                "Doctor",
                MIDNIGHT + timedelta(hours=8),
                MIDNIGHT + timedelta(hours=9),
                Sensitivity=2,
            ),
            FakeAppointment(
                "Workshop",
                MIDNIGHT + timedelta(days=2, hours=9),
                MIDNIGHT + timedelta(days=2, hours=12),
            ),
        ]
    )


def _workload(db: sqlite3.Connection, namespace: FakeNamespace | None) -> WorkloadService:
    calendar = CalendarService(connector(namespace), FILTER)
    return WorkloadService(
        ProjectRepository(db), ProposalRepository(db), lambda: TODAY, calendar=calendar
    )


def test_t_outlook_03_brief_shows_todays_events(memory_db: sqlite3.Connection) -> None:
    workload = _workload(memory_db, _calendar()).assess()
    assert [e.start.hour for e in workload.events] == [8, 14]
    html = brief_html(workload)
    assert "08:00–09:00 (privé)" in html and "14:00–15:00 Orion review (Room 2)" in html
    assert "Doctor" not in html and "FICTIVE" not in html and "Workshop" not in html

    closed = _workload(memory_db, None).assess()
    assert closed.calendar_unavailable and "Outlook" in brief_html(closed)


def test_t_load_04_meetings_count_in_the_brief_and_for_the_agent(
    memory_db: sqlite3.Connection,
) -> None:
    # Asked by the maintainer: a day full of meetings is load too, not only tasks.
    calendar = CalendarService(connector(_calendar()), FILTER)
    service = WorkloadService(
        ProjectRepository(memory_db),
        ProposalRepository(memory_db),
        lambda: TODAY,
        calendar=calendar,
        now=lambda: NOW,  # 9:30
    )
    workload = service.assess()
    today, _, workshop_day, *_ = workload.days
    assert today.busy_minutes == 120  # labelled board counts (its time only), 8:00 is early
    assert today.free_minutes == 30 + 180 + 150
    assert workshop_day.busy_minutes == 180
    html = unescape(brief_html(workload))
    assert "Réunions aujourd'hui : 2 h ; temps libre restant : 6 h" in html
    assert "09:30–10:00, 11:00–14:00, 15:00–17:30" in html
    assert "FICTIVE" not in html
    tools = ReadTools(
        SearchService(IndexRepository(memory_db)),
        ProjectService(ProjectRepository(memory_db)),
        service.assess,
        lambda text: "FICTIVE-SECRET" not in text,
    )
    answer = tools.run(ToolCall("get_workload", {}))
    assert "load normal" in answer and "meetings 3 h (35% of the working day)" in answer
    assert "FICTIVE" not in answer and "board" not in answer


def _without_ids(listed: str) -> list[str]:
    """Event lines without their short id (`#…`, for propose_* tools)."""
    return [re.sub(r" #[0-9a-f]{8}$", "", line) for line in listed.splitlines()]


def test_agent_lists_coming_events(memory_db: sqlite3.Connection) -> None:
    workload = _workload(memory_db, _calendar())
    calendar = workload.calendar
    assert calendar is not None
    tools = ReadTools(
        SearchService(IndexRepository(memory_db)),
        ProjectService(ProjectRepository(memory_db)),
        workload.assess,
        lambda text: "FICTIVE-SECRET" not in text,
        calendar.coming,
        today=lambda: TODAY,
    )
    listed = tools.run(ToolCall("list_events", {"days": 3}))
    assert _without_ids(listed) == [
        "events from Wednesday 2027-03-10 to Friday 2027-03-12:",
        "event 2027-03-10 08:00-09:00 | private event",
        "event 2027-03-10 14:00-15:00 | Orion review | Room 2",
        "event 2027-03-12 09:00-12:00 | Workshop",
    ]
    assert "Orion review" in tools.run(ToolCall("get_workload", {}))

    without = ReadTools(
        SearchService(IndexRepository(memory_db)),
        ProjectService(ProjectRepository(memory_db)),
        workload.assess,
        lambda text: True,
    )
    assert without.run(ToolCall("list_events", {})) == "no calendar connected"


def test_agent_lists_the_events_of_a_given_day(memory_db: sqlite3.Connection) -> None:
    # Bug: asked for tomorrow, the agent could only list from today on, so `days: 1`
    # showed today and the agent said tomorrow was empty.
    calendar = _workload(memory_db, _calendar()).calendar
    assert calendar is not None
    tools = ReadTools(
        SearchService(IndexRepository(memory_db)),
        ProjectService(ProjectRepository(memory_db)),
        _workload(memory_db, None).assess,
        lambda text: "FICTIVE-SECRET" not in text,
        calendar.coming,
        today=lambda: TODAY,
    )
    friday = tools.run(ToolCall("list_events", {"start": "2027-03-12", "days": 1}))
    assert _without_ids(friday) == [
        "events from Friday 2027-03-12 to Friday 2027-03-12:",
        "event 2027-03-12 09:00-12:00 | Workshop",
    ]
    thursday = tools.run(ToolCall("list_events", {"start": "2027-03-11", "days": 1}))
    assert thursday == "no event from Thursday 2027-03-11 to Thursday 2027-03-11"
    assert tools.run(ToolCall("list_events", {"start": "next week"})).startswith("invalid start")


def test_events_tool_offered_only_with_a_calendar() -> None:
    raw = {"name": "list_events", "args": {"days": 2}}
    without = available_tools(calendar=False)
    assert "list_events" not in without
    assert check_call(raw, without) is None  # not offered: the call is dropped
    assert check_call(raw, available_tools(calendar=True)) == ToolCall("list_events", {"days": 2})


def test_emails_tool_offered_only_with_the_mailbox() -> None:
    raw = {"name": "list_emails", "args": {"days": 3}}
    assert check_call(raw, available_tools(calendar=True)) is None
    assert check_call(raw, available_tools(calendar=True, emails=True)) == ToolCall(
        "list_emails", {"days": 3}
    )


def test_agent_lists_indexed_emails_newest_first(
    memory_db: sqlite3.Connection, repo: IndexRepository, tmp_path: Path
) -> None:
    # Bug: asked for the emails to handle, the agent said it had no access to the mailbox.
    tools = ReadTools(
        SearchService(repo),
        ProjectService(ProjectRepository(memory_db)),
        _workload(memory_db, None).assess,
        lambda text: "FICTIVE-SECRET" not in text,
        emails=lambda days: recent_emails(repo.known_paths(MAIL_KIND), TODAY, days),
    )
    assert "no email received" in tools.run(ToolCall("list_emails", {}))

    inbox = [_mail(1, "Review on Thursday."), _mail(3, "Agenda."), _mail(40, "Old news.")]
    _index(repo, tmp_path, connector(FakeNamespace(inbox=inbox))).refresh()
    listed = tools.run(ToolCall("list_emails", {"days": 7})).splitlines()
    assert [line.split(" — ")[1].split(" #")[0] for line in listed] == ["Orion 1", "Orion 3"]
    assert "Orion 40" in tools.run(ToolCall("list_emails", {"days": 90}))


def test_agent_sees_which_emails_are_unread(
    memory_db: sqlite3.Connection, repo: IndexRepository, tmp_path: Path
) -> None:
    # Bug: Tancrède never read the unread state, so the agent made it up.
    unread = _mail(1, "Review on Thursday.")
    unread.UnRead = True
    index = _index(repo, tmp_path, connector(FakeNamespace(inbox=[unread, _mail(2, "Agenda.")])))
    tools = ReadTools(
        SearchService(repo),
        ProjectService(ProjectRepository(memory_db)),
        _workload(memory_db, None).assess,
        lambda text: "FICTIVE-SECRET" not in text,
        emails=lambda days: email_lines(index.current_emails(), TODAY, days),
    )
    listed = tools.run(ToolCall("list_emails", {})).splitlines()
    assert [line.rsplit(" | ", 1)[1] for line in listed] == ["unread", "read"]
    assert "Orion 1" in listed[0]

    index.mail_changed()  # a confirmed action changed the mailbox: read it again
    unread.UnRead = False
    listed = tools.run(ToolCall("list_emails", {})).splitlines()
    assert [line.rsplit(" | ", 1)[1] for line in listed] == ["read", "read"]


def test_t_pseudo_02_email_people_never_reach_the_model(
    memory_db: sqlite3.Connection, tmp_path: Path
) -> None:
    pseudonyms = Pseudonymizer(PseudonymRepository(memory_db))
    mail = FakeMail(
        "id-1",
        "Orion review",
        NOW - timedelta(days=1),
        "Call me back, or write to camille.petit@orion.example.",
        SenderName="Camille Petit",
        To="Sam Durand; Alex Martin",
    )
    index = IndexService(
        LocalFolderRepository(AllowedFolders([tmp_path])),
        FILTER,
        IndexRepository(memory_db),
        connector(FakeNamespace(inbox=[mail])),
        people=pseudonyms.register_headers,
    )
    index.refresh()
    hit = SearchService(IndexRepository(memory_db)).search("Orion review")[0]
    sent = pseudonyms.mask(f"{hit.path_ref}\n{hit.text}")
    for secret in ("Camille Petit", "Sam Durand", "Alex Martin", "@orion.example"):
        assert secret not in sent
    assert pseudonyms.unmask(sent) == f"{hit.path_ref}\n{hit.text}"


# --- reversible actions (issue #37) -----------------------------------------------------


def test_only_allowed_emails_can_be_acted_upon(
    memory_db: sqlite3.Connection, repo: IndexRepository, tmp_path: Path
) -> None:
    items = MailItemRepository(memory_db)
    inbox = [_mail(1, "Review on Thursday."), _mail(2, "FICTIVE-SECRET figures.")]
    mailbox = connector(FakeNamespace(inbox=inbox))
    index = IndexService(
        LocalFolderRepository(AllowedFolders([tmp_path])), FILTER, repo, mailbox, mail_items=items
    )
    index.refresh()
    allowed, excluded = mail_digest("id-1"), mail_digest("id-2")
    assert items.entry_id(allowed) == "id-1" and items.entry_id(excluded) is None
    reference = items.reference(allowed)
    assert reference is not None and reference.endswith(f"#{allowed}")
    IndexService(
        LocalFolderRepository(AllowedFolders([tmp_path])), FILTER, repo, None, mail_items=items
    ).refresh()  # connector off: nothing left to act upon
    assert items.entry_id(allowed) is None


def test_action_tools_are_offered_only_when_enabled() -> None:
    assert not {"propose_mail_read", "propose_draft"} & set(available_tools(calendar=True))
    tools = available_tools(calendar=True, mail=frozenset({ActionKind.MAIL_DRAFT}))
    assert "propose_draft" in tools and "propose_mail_move" not in tools
    call = check_call(
        {"name": "propose_mail_move", "args": {"mail": "#ab12cd34", "folder": "X"}}, tools
    )
    assert call is None  # not offered: dropped


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ("outlook: 2027-03-09 10:00 Alex Martin — Orion #ab12cd34", "mail:ab12cd34"),
        ("#AB12CD34", "mail:ab12cd34"),
        ("ab12cd34", "mail:ab12cd34"),
    ],
)
def test_mail_target_from_what_the_model_gives(reference: str, expected: str) -> None:
    assert mail_target(reference) == expected


def test_mail_target_needs_an_id() -> None:
    with pytest.raises(InvalidInput):
        mail_target("the email from Alex")


def _blocked_calendar() -> FakeNamespace:
    def at(hour: int, days: int = 0) -> datetime:
        return MIDNIGHT + timedelta(days=days, hours=hour)

    return FakeNamespace(
        calendar=[
            FakeAppointment("Point Orion", at(11), at(12)),
            FakeAppointment("Webinaire", at(10), at(11), BusyStatus=0),  # shown as free
            FakeAppointment("Rapport Helios", at(14), at(16), Categories="Rouge, Concentration"),
            FakeAppointment("Dentiste", at(12), at(13), Sensitivity=2, Categories="Perso"),
            FakeAppointment("Congés", at(0, 1), at(0, 2), AllDayEvent=True),
            FakeAppointment("Atelier", at(9, 1), at(12, 1)),  # during the leave
        ]
    )


def test_t_load_08_09_focus_leave_and_personal_time_are_not_meetings(
    memory_db: sqlite3.Connection,
) -> None:
    # Asked by the maintainer: blocks kept to work, leave, travel and personal time
    # must not count as meetings.
    calendar = CalendarService(connector(_blocked_calendar()), FILTER)
    service = WorkloadService(
        ProjectRepository(memory_db),
        ProposalRepository(memory_db),
        lambda: TODAY,
        calendar=calendar,
        now=lambda: NOW,  # 9:30
    )
    workload = service.assess()
    today, leave_day, *_ = workload.days
    assert today.busy_minutes == 60  # only Point Orion; the webinar is shown as free
    assert today.personal_minutes == 60  # private item, recognised by its category
    assert today.focus_slots == ((MIDNIGHT + timedelta(hours=14), MIDNIGHT + timedelta(hours=16)),)
    assert leave_day.off and leave_day.busy_minutes == 0
    html = unescape(brief_html(workload))
    assert "Concentration : 2 h (14:00–16:00)." in html and "Perso : 1 h." in html
    assert "14:00–16:00 Rapport Helios — concentration" in html
    assert "12:00–13:00 (privé) — perso" in html and "Dentiste" not in html
    tools = ReadTools(
        SearchService(IndexRepository(memory_db)),
        ProjectService(ProjectRepository(memory_db)),
        service.assess,
        lambda text: "FICTIVE-SECRET" not in text,
    )
    answer = tools.run(ToolCall("get_workload", {}))
    assert "focus blocks 14:00-16:00; not working 1 h" in answer
    assert "not working (leave, travel or personal time)" in answer
    assert "Rapport Helios | focus block: free time to work, not a meeting" in answer


def test_invitations_name_their_organiser_and_hide_it_from_the_model(
    memory_db: sqlite3.Connection,
) -> None:
    # Asked by the maintainer: "invitation #id" weighs the reply down; who invited helps.
    invitation = FakeAppointment(
        "Orion review",
        MIDNIGHT + timedelta(hours=14),
        MIDNIGHT + timedelta(hours=15),
        EntryID="meeting-1",
        MeetingStatus=3,
        Organizer="Sam Durand",
    )
    pseudonyms = Pseudonymizer(PseudonymRepository(memory_db))
    calendar = CalendarService(
        connector(FakeNamespace(calendar=[invitation])), FILTER, people=pseudonyms.register_headers
    )
    [event] = calendar.day(TODAY)
    assert event.organizer == "Sam Durand"
    assert "14:00–15:00 Orion review — invitation de Sam Durand" in unescape(
        brief_html(_workload_with(memory_db, calendar).assess())
    )
    line = event_line(event)
    assert line.startswith(
        "event 2027-03-10 14:00-15:00 | Orion review | invitation from Sam Durand #"
    )
    assert "Sam Durand" not in pseudonyms.mask(line)  # registered before any model call


def _workload_with(db: sqlite3.Connection, calendar: CalendarService) -> WorkloadService:
    return WorkloadService(
        ProjectRepository(db), ProposalRepository(db), lambda: TODAY, calendar=calendar
    )


def test_calendar_finds_a_listed_event_by_its_short_id() -> None:
    calendar = CalendarService(connector(_calendar()), FILTER, today=lambda: TODAY)
    listed = {e.subject: e for e in calendar.coming(TODAY, 3)}
    review = listed["Orion review"]
    assert calendar.find(review.ref) == review
    assert calendar.find("00000000") is None
    [private] = [e for e in calendar.coming(TODAY, 3) if e.private]
    assert not private.ref  # no short id, so no card can target it
