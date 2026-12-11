"""Daily brief and replies as shown in the chat (escaped, French texts)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from html import unescape

from tancrede.domain.day_load import DayLoad
from tancrede.domain.evidence import Answer, AnswerStatus
from tancrede.domain.projects import Task, TaskStatus
from tancrede.domain.rituals import Ritual, RitualKind
from tancrede.domain.workload import TaskItem, assess
from tancrede.i18n import t
from tancrede.services.assistant_service import Reply, ReplyKind
from tancrede.ui.presenters import brief_html, meetings_line, reply_html, ritual_html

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


def test_t_load_08_morning_plan_suggests_the_next_focus_block() -> None:
    workload = assess(_items(), TODAY, 0)
    noon = datetime.combine(TODAY, time(12))
    focus = ((noon + timedelta(hours=2), noon + timedelta(hours=4)),)
    day = DayLoad(TODAY, 510, 60, 300, ((noon, noon + timedelta(hours=5)),), focus_slots=focus)
    ritual = Ritual(RitualKind.MORNING, replace(workload, days=(day,)), focus=workload.priorities)
    title = workload.priorities[0].item.task.title
    html = unescape(ritual_html(ritual))
    assert f"Créneau de concentration 14:00–16:00 : idéal pour « {title} »." in html
    assert "Concentration : 2 h (14:00–16:00)." in html
    no_focus = Ritual(RitualKind.MORNING, workload, focus=workload.priorities)
    assert "Créneau de concentration" not in unescape(ritual_html(no_focus))


def test_t_load_09_a_day_off_says_so() -> None:
    day = DayLoad(TODAY, 0, 0, 0, (), away_minutes=510)
    assert meetings_line(day) == t("ui.brief.day_off")
