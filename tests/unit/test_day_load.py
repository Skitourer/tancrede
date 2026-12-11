"""T-LOAD-04…06: meetings against the working day, and the load level (SPEC §14)."""

from __future__ import annotations

from datetime import date, datetime, time

from tancrede.domain.calendar import TimeBlock, TimeKind
from tancrede.domain.day_load import (
    DayLoad,
    LoadLevel,
    WorkHours,
    day_load,
    duration,
    load_level,
    work_days,
)

DAY = date(2027, 3, 9)  # a Tuesday
HOURS = WorkHours()  # 9:00 to 17:30: 510 minutes


def at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute))


def meetings(*times: tuple[datetime, datetime]) -> list[TimeBlock]:
    return [TimeBlock(start, end, TimeKind.MEETING) for start, end in times]


def test_t_load_04_overlaps_count_once_and_outside_hours_not_at_all() -> None:
    load = day_load(
        DAY,
        meetings((at(8), at(10)), (at(9, 30), at(11)), (at(14), at(15)), (at(18), at(19))),
        HOURS,
    )
    assert load.window_minutes == 510
    assert load.busy_minutes == 120 + 60  # 9:00-11:00 and 14:00-15:00
    assert load.free_slots == ((at(11), at(14)), (at(15), at(17, 30)))
    assert load.free_minutes == 330


def test_free_time_today_starts_now_and_short_gaps_are_not_free() -> None:
    load = day_load(
        DAY, meetings((at(13), at(16)), (at(16, 20), at(17, 10))), HOURS, now=at(12, 45)
    )
    assert load.free_slots == ()  # 12:45-13:00, 16:00-16:20, 17:10-17:30: all under 30 min
    assert load.free_minutes == 0
    assert load.share == (180 + 50) / 510


def test_work_days_skip_the_weekend() -> None:
    friday = date(2027, 3, 12)
    assert work_days(friday) == [friday, *(date(2027, 3, d) for d in (15, 16, 17, 18))]


def _day(busy: int, free: int = 300) -> DayLoad:
    return DayLoad(DAY, 510, busy, free, ())


def _level(days: tuple[DayLoad, ...], overdue: int = 0, today: int = 0, soon: int = 0):  # noqa: ANN202
    return load_level(
        overdue=overdue, due_today=today, due_soon=soon, weekly_limit=5, days=days, hours=HOURS
    )


def test_t_load_05_levels_follow_the_rules() -> None:
    quiet = (_day(60),)
    assert _level(quiet).level is LoadLevel.NORMAL
    assert _level(quiet, overdue=1).level is LoadLevel.OVERLOAD
    assert _level(quiet, soon=6).level is LoadLevel.OVERLOAD
    assert _level(quiet, soon=4).level is LoadLevel.HIGH
    assert _level((_day(255),)).level is LoadLevel.HIGH  # meetings on half the day
    assert _level((_day(383),)).level is LoadLevel.HIGH  # saturated, but nothing due
    assert _level((_day(383),), today=1).level is LoadLevel.OVERLOAD  # saturated and due
    assert _level((_day(60, free=90),), today=1).level is LoadLevel.HIGH  # under 2 h free
    assert _level((_day(60), _day(400), _day(400))).level is LoadLevel.HIGH  # 2 saturated


def test_t_load_06_reasons_explain_the_level() -> None:
    result = _level((_day(400, free=90),), overdue=1, today=2)
    keys = [reason.key for reason in result.reasons]
    assert keys == ["load.overdue", "load.saturated_today", "load.tight_today"]
    assert result.reasons[1].params == {"busy": "6 h 40", "free": "1 h 30"}
    assert duration(45) == "45 min" and duration(120) == "2 h"


def test_t_load_08_focus_blocks_are_free_time_not_meetings() -> None:
    load = day_load(
        DAY,
        [*meetings((at(9), at(11))), TimeBlock(at(14), at(16), TimeKind.FOCUS)],
        HOURS,
    )
    assert load.busy_minutes == 120 and load.window_minutes == 510
    assert load.free_slots == ((at(11), at(17, 30)),)
    assert load.focus_slots == ((at(14), at(16)),) and load.focus_minutes == 120


def test_t_load_08_focus_time_already_past_is_not_offered() -> None:
    load = day_load(DAY, [TimeBlock(at(10), at(12), TimeKind.FOCUS)], HOURS, now=at(11))
    assert load.focus_slots == ((at(11), at(12)),)


def test_t_load_09_leave_travel_and_personal_time_shorten_the_working_day() -> None:
    load = day_load(
        DAY,
        [
            TimeBlock(at(13, 30), at(17, 30), TimeKind.AWAY),  # afternoon off
            TimeBlock(at(12), at(13, 30), TimeKind.PERSONAL),  # sport at lunch
            *meetings((at(9), at(11)), (at(15), at(16))),  # cancelled by the leave
        ],
        HOURS,
    )
    assert load.away_minutes == 240 and load.personal_minutes == 90
    assert load.window_minutes == 510 - 240 - 90
    assert load.busy_minutes == 120  # the 15:00 meeting falls in the leave
    assert load.free_slots == ((at(11), at(12)),)
    assert load.share == 120 / 180 and not load.off


def test_t_load_09_a_day_off_has_no_load() -> None:
    whole_day = datetime.combine(DAY, time())
    load = day_load(
        DAY,
        [TimeBlock(whole_day, at(23, 59), TimeKind.AWAY), *meetings((at(9), at(17)))],
        HOURS,
    )
    assert load.off and load.busy_minutes == 0 and load.share == 0.0
    assert load.free_slots == ()
