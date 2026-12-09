"""Outlook connector (SPEC §17) on fake COM objects: emails, calendar, safeguards."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tancrede.adapters.outlook import (
    MAIL_PREFIX,
    MailMessage,
    com_errors,
    mail_document,
    mail_reference,
    outlook_installed,
    windows_date_format,
)
from tancrede.app.bootstrap import connect_outlook
from tancrede.config.profiles import Profile, check_profile, default_dev_settings, resolve_paths
from tancrede.config.settings import LabelRule, OutlookConfig
from tancrede.config.template import ConfigAnswers, render_config
from tancrede.domain.calendar import CalendarEvent
from tancrede.domain.errors import ConfigError, ProfileViolation, SourceUnavailable
from tancrede.policy.classification import ClassificationFilter
from tancrede.services.calendar_service import CalendarService
from tests.helpers_outlook import (
    NOW,
    BrokenMail,
    FakeAppointment,
    FakeComError,
    FakeFolder,
    FakeMail,
    FakeNamespace,
    connector,
)

FILTER = ClassificationFilter([LabelRule(name="FICTIVE-SECRET")])
TODAY = NOW.date()


def _mail(number: int, days_ago: float, **fields: Any) -> FakeMail:
    received = NOW - timedelta(days=days_ago)
    return FakeMail(f"id-{number}", f"Orion update {number}", received, **fields)


# --- emails -------------------------------------------------------------------------------


def test_emails_newest_first_within_the_window() -> None:
    inbox = [_mail(1, 100), _mail(2, 1), _mail(3, 10)]
    messages = connector(FakeNamespace(inbox=inbox), mail_days=30).messages()
    assert [m.entry_id for m in messages] == ["id-2", "id-3"]
    assert messages[0].sender == "Alex Martin" and messages[0].received == NOW - timedelta(days=1)


def test_emails_capped_across_folders() -> None:
    namespace = FakeNamespace(inbox=[_mail(n, n) for n in range(1, 6)], sent=[_mail(9, 1)])
    messages = connector(namespace, mail_folders=["inbox", "sent"], mail_max_items=3).messages()
    assert [m.entry_id for m in messages] == ["id-1", "id-2", "id-3"]


def test_private_and_confidential_emails_are_skipped_by_default() -> None:
    inbox = [_mail(1, 1, Sensitivity=2), _mail(2, 1, Sensitivity=3), _mail(3, 1, Sensitivity=1)]
    assert [m.entry_id for m in connector(FakeNamespace(inbox=inbox)).messages()] == ["id-3"]
    kept = connector(FakeNamespace(inbox=inbox), skip_private=False).messages()
    assert len(kept) == 3


def test_other_items_and_unreadable_items_are_skipped() -> None:
    meeting_request = _mail(1, 1, Class=53)
    inbox = [meeting_request, BrokenMail(), _mail(2, 2)]
    assert [m.entry_id for m in connector(FakeNamespace(inbox=inbox)).messages()] == ["id-2"]


def test_folder_paths_under_the_mailbox_root() -> None:
    orion = FakeFolder([_mail(7, 1)])
    namespace = FakeNamespace(root_children={"Projects": FakeFolder(children={"Orion": orion})})
    messages = connector(namespace, mail_folders=["Projects/Orion"]).messages()
    assert [m.entry_id for m in messages] == ["id-7"]
    with pytest.raises(SourceUnavailable) as error:
        connector(namespace, mail_folders=["Projects/Helios"]).messages()
    assert error.value.code == "outlook_folder"


def test_outlook_not_answering() -> None:
    with pytest.raises(SourceUnavailable) as error:
        connector(None).messages()
    assert error.value.code == "outlook_unavailable"


def test_mail_reference_is_readable_stable_and_distinct() -> None:
    first = MailMessage("A1", "Review", "Alex", "Sam", datetime(2027, 3, 9, 14, 5), "Body")
    twin = MailMessage("B2", "Review", "Alex", "Sam", datetime(2027, 3, 9, 14, 5), "Body")
    reference = mail_reference(first)
    assert reference.startswith(MAIL_PREFIX) and "2027-03-09 14:05 Alex — Review" in reference
    assert reference == mail_reference(first) != mail_reference(twin)


def test_mail_document_carries_headers_for_classification() -> None:
    message = MailMessage(
        "A1", "Budget", "Alex", "Sam", datetime(2027, 3, 9), "x" * 30_000, "FICTIVE-SECRET"
    )
    document = mail_document(message)
    assert document.text.startswith("Subject: Budget\nFrom: Alex\nTo: Sam")
    assert len(document.text) < 21_000  # long bodies are cut
    assert not FILTER.classify(document).allowed  # the category alone excludes it


# --- calendar -----------------------------------------------------------------------------


def _appointment(subject: str, start_hour: int, hours: int = 1, **fields: Any) -> FakeAppointment:
    start = datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=start_hour)
    return FakeAppointment(subject, start, start + timedelta(hours=hours), **fields)


def test_events_of_the_window_in_order() -> None:
    calendar = [
        _appointment("Orion review", 14, Location="Room 2"),
        _appointment("Yesterday", -20),
        _appointment("Standup", 9),
        _appointment("Tomorrow", 30),
        _appointment("Task request", 10, Class=48),
    ]
    namespace = FakeNamespace(calendar=calendar)
    start = datetime.combine(TODAY, datetime.min.time())
    events = connector(namespace).events(start, start + timedelta(days=1))
    assert [e.subject for e in events] == ["Standup", "Orion review"]
    assert events[1].location == "Room 2"
    items = namespace.folders[9].Items
    assert items.IncludeRecurrences
    assert items.filters == ["[Start] < '2027-03-11 00:00' AND [End] > '2027-03-10 00:00'"]


def test_private_events_keep_their_times_only() -> None:
    namespace = FakeNamespace(
        calendar=[_appointment("Doctor", 11, Sensitivity=2, Location="Lyon", Body="details")]
    )
    start = datetime.combine(TODAY, datetime.min.time())
    (event,) = connector(namespace).events(start, start + timedelta(days=1))
    assert event.private and (event.subject, event.location, event.detail) == ("", "", "")
    assert event.start.hour == 11


class _Source:
    def __init__(self, events: list[CalendarEvent]) -> None:
        self.events_list = events
        self.calls = 0

    def events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        self.calls += 1
        return self.events_list


def _event(subject: str, hour: int, **fields: Any) -> CalendarEvent:
    start = datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=hour)
    return CalendarEvent(subject, start, start + timedelta(hours=1), **fields)


def test_calendar_service_filters_labels_sorts_and_caches() -> None:
    clock = [0.0]
    source = _Source(
        [
            _event("Orion review", 14),
            _event("Board", 10, detail="FICTIVE-SECRET agenda"),
            _event("", 8, private=True),
        ]
    )
    service = CalendarService(source, FILTER, monotonic=lambda: clock[0])
    assert [e.start.hour for e in service.day(TODAY)] == [8, 14]
    service.day(TODAY)
    assert source.calls == 1
    clock[0] = 61.0
    service.coming(TODAY, 7)
    service.day(TODAY)
    assert source.calls == 3


# --- safeguards and configuration ---------------------------------------------------------


def test_t_outlook_04_dev_profile_never_reads_outlook(
    repo: Path, clean_env: dict[str, str]
) -> None:
    paths = resolve_paths(Profile.DEV, clean_env, repo)
    base = default_dev_settings(repo)
    enabled = base.model_copy(update={"outlook": OutlookConfig(enabled=True)})
    with pytest.raises(ProfileViolation) as error:
        check_profile(Profile.DEV, enabled, paths, repo)
    assert error.value.code == "dev_outlook"
    check_profile(Profile.DEV, base, paths, repo)


def test_connector_off_by_default_and_windows_only() -> None:
    settings = default_dev_settings(Path())
    assert connect_outlook(settings).connector is None
    if sys.platform != "win32":
        enabled = settings.model_copy(update={"outlook": OutlookConfig(enabled=True)})
        with pytest.raises(ConfigError) as error:
            connect_outlook(enabled)
        assert error.value.code == "outlook_windows_only"
        with pytest.raises(SourceUnavailable):
            windows_date_format(NOW)


def test_windows_without_classic_outlook_runs_as_off_with_a_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    enabled = default_dev_settings(Path()).model_copy(
        update={"outlook": OutlookConfig(enabled=True)}
    )
    link = connect_outlook(enabled, installed=lambda: False)
    assert link.connector is None
    assert link.notice == "notices.outlook_not_installed"


def test_unregistered_outlook_is_told_apart_from_a_closed_one() -> None:
    def missing() -> Any:
        raise FakeComError(-2147221005, "Invalid class string", None, None)

    def closed() -> Any:
        raise FakeComError(-2147023174, "The RPC server is unavailable.", None, None)

    for connect, code in ((missing, "outlook_not_installed"), (closed, "outlook_unavailable")):
        with pytest.raises(SourceUnavailable) as error:
            connector(FakeNamespace(), connect=connect).messages()
        assert error.value.code == code


def test_installed_check_is_false_outside_windows() -> None:
    if sys.platform != "win32":
        assert outlook_installed() is False


def test_config_bounds() -> None:
    with pytest.raises(ValueError):
        OutlookConfig(mail_days=0)
    assert OutlookConfig().mail_folders == ["inbox"]


def test_generated_config_has_the_outlook_switch_off() -> None:
    text = render_config(
        ConfigAnswers(
            mode="enclave",
            allowed_folders=[],
            base_url="http://localhost:11434/v1",
            model="fictive-model",
            allowed_hosts=[],
            excluded_labels=["FICTIVE-SECRET"],
        )
    )
    assert "[outlook]\n" in text and "enabled = false" in text


@pytest.mark.skipif(sys.platform != "win32", reason="Windows regional settings")
def test_windows_date_format_uses_the_regional_settings() -> None:
    text = windows_date_format(datetime(2027, 3, 21, 14, 5))
    assert "2027" in text or "27" in text
    assert "21" in text
    assert [e.__name__ for e in com_errors()] == ["com_error"]  # pywin32 installed on Windows
