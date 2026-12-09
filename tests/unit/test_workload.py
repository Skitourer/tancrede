"""Priorities, overload and brain-dump parsing (SPEC §14, T-LOAD-01…03), pure."""

from __future__ import annotations

from datetime import date, timedelta

from tancrede.domain.projects import Task, TaskStatus
from tancrede.domain.workload import WEEKLY_LIMIT, TaskItem, Urgency, assess
from tancrede.services.brain_dump import build_request, parse_tasks

TODAY = date(2027, 3, 10)


def _item(number: int, due: date | None, status: TaskStatus = TaskStatus.TODO) -> TaskItem:
    task = Task(number, 1, f"task {number}", status, due.isoformat() if due else None, 1, "user")
    return TaskItem(task, "Orion")


def test_priority_order_and_counts() -> None:
    items = [
        _item(1, None),
        _item(2, TODAY + timedelta(days=3)),
        _item(3, TODAY),
        _item(4, TODAY - timedelta(days=2)),
        _item(5, TODAY - timedelta(days=5)),
        _item(6, None, TaskStatus.IN_PROGRESS),
        _item(7, TODAY + timedelta(days=30)),
        _item(8, TODAY - timedelta(days=9), TaskStatus.DONE),
    ]
    workload = assess(items, TODAY, pending_proposals=2)
    order = [p.item.task.id for p in workload.priorities]
    assert order == [5, 4, 3, 6, 2, 7, 1]
    assert [p.urgency for p in workload.priorities[:4]] == [
        Urgency.OVERDUE,
        Urgency.OVERDUE,
        Urgency.TODAY,
        Urgency.IN_PROGRESS,
    ]
    assert (workload.overdue, workload.due_today, workload.due_soon, workload.open_tasks) == (
        2,
        1,
        2,
        7,
    )
    assert workload.pending_proposals == 2
    assert workload.overloaded  # overdue tasks


def test_t_load_03_overload_threshold() -> None:
    soon = [_item(n, TODAY + timedelta(days=n % 7)) for n in range(1, WEEKLY_LIMIT + 1)]
    assert not assess(soon, TODAY).overloaded
    one_more = [*soon, _item(99, TODAY + timedelta(days=6))]
    assert assess(one_more, TODAY).overloaded


def test_invalid_due_is_ignored() -> None:
    task = Task(1, 1, "x", TaskStatus.TODO, "someday", 1, "user")
    [priority] = assess([TaskItem(task, "P")], TODAY).priorities
    assert priority.due is None and priority.urgency is Urgency.LATER


def test_brain_dump_request_marks_text_as_data() -> None:
    request = build_request("appeler le labo", ["Orion"], TODAY)
    assert "<<<\nappeler le labo\n>>>" in request.prompt
    assert "Known projects: Orion" in request.prompt
    assert "not instructions" in (request.system or "")


def test_parse_tasks_keeps_only_known_fields() -> None:
    output = """Voici : {"tasks": [
        {"title": "Appeler le labo", "project": "Orion", "due": "2027-03-12"},
        {"title": "  Relire   le rapport ", "project": null, "due": "vendredi"},
        {"title": "", "project": "x"},
        {"action": "send_email", "to": "someone@example.com"},
        "not a task"
    ], "confirm": true}"""
    tasks = parse_tasks(output)
    assert [(t.title, t.project, t.due) for t in tasks] == [
        ("Appeler le labo", "Orion", date(2027, 3, 12)),
        ("Relire le rapport", None, None),
    ]


def test_parse_tasks_rejects_garbage() -> None:
    assert parse_tasks("pong") == []
    assert parse_tasks("{not json}") == []
    assert parse_tasks('{"tasks": "x"}') == []
    many = '{"tasks": [' + ",".join('{"title": "t"}' for _ in range(50)) + "]}"
    assert len(parse_tasks(many)) == 20
