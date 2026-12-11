"""Daily brief and replies as shown in the chat (escaped, French texts)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from tancrede.domain.day_load import DayLoad
from tancrede.domain.evidence import Answer, AnswerStatus
from tancrede.domain.projects import Task, TaskStatus
from tancrede.domain.workload import TaskItem, assess
from tancrede.i18n import t
from tancrede.services.assistant_service import Reply, ReplyKind
from tancrede.ui.presenters import brief_html, reply_html

TODAY = date(2027, 3, 10)


def unescape_quotes(html: str) -> str:
    return html.replace("&#x27;", "'")


def _items() -> list[TaskItem]:
    return [
        TaskItem(Task(1, 1, "<Relire>", TaskStatus.TODO, "2027-03-01", 1, "user"), "Orion"),
        TaskItem(Task(2, 1, "Banc", TaskStatus.TODO, TODAY.isoformat(), 1, "user"), "Orion"),
        TaskItem(Task(3, 1, "Plus tard", TaskStatus.TODO, None, 1, "user"), "Helios"),
    ]


def test_brief_lists_priorities_alert_and_advice() -> None:
    html = unescape_quotes(
        brief_html(assess(_items(), TODAY, pending_proposals=2), "Commencez <vite>.")
    )
    assert "Point du jour — 10/03/2027" in html
    assert "3 tâche(s) ouverte(s) : 1 en retard, 1 pour aujourd'hui" in html
    assert t("ui.brief.overloaded") in html
    assert "&lt;Relire&gt; — Orion (en retard, échéance 01/03/2027)" in html
    assert "Plus tard — Helios (plus tard)" in html
    assert "2 proposition(s) attendent" in html
    assert "Commencez &lt;vite&gt;." in html


def test_empty_brief() -> None:
    html = brief_html(assess([], TODAY))
    assert "Aucune tâche ouverte" in html and "<ol>" not in html


def test_general_answer_is_flagged() -> None:
    html = reply_html(Reply(ReplyKind.ANSWER, answer=Answer(AnswerStatus.GENERAL, "Texte")))
    assert "sans source" in html and "Texte" in html


def test_local_texts_keep_their_lines() -> None:
    html = reply_html(Reply(ReplyKind.TEXT, "assistant.help"))
    assert html.count("<p>") == len(t("assistant.help").split("\n"))


def test_brief_reply_without_tasks_uses_brief() -> None:
    workload = assess([], TODAY + timedelta(days=1))
    assert "11/03/2027" in reply_html(Reply(ReplyKind.BRIEF, workload=workload))


def test_brief_explains_a_saturated_day() -> None:
    # A task due today on a day of meetings: overload, with the reasons in plain words.
    items = [_items()[1]]
    saturated = DayLoad(TODAY, 510, 400, 60, ())
    html = unescape_quotes(brief_html(replace(assess(items, TODAY), days=(saturated,))))
    assert t("ui.brief.overloaded") in html
    assert "journée saturée : 6 h 40 de réunions, 1 h libres" in html
    assert "1 tâche(s) due(s) aujourd'hui et seulement 1 h libres" in html
    assert "Réunions aujourd'hui : 6 h 40 ; temps libre restant : 1 h." in html


def test_high_load_is_shown_with_its_reason() -> None:
    busy = DayLoad(TODAY, 510, 300, 210, ())
    html = unescape_quotes(brief_html(replace(assess([_items()[2]], TODAY), days=(busy,))))
    assert t("ui.brief.high") in html and "aujourd'hui : 5 h de réunions, 3 h 30 libres" in html
    assert t("ui.brief.overloaded") not in html
