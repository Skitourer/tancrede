"""T-LOAD-04…06: meetings against the working day, and the load level (SPEC §14)."""

from __future__ import annotations

from datetime import date, datetime, time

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


def test_t_load_04_overlaps_count_once_and_outside_hours_not_at_all() -> None:
    load = day_load(
        DAY,
        [(at(8), at(10)), (at(9, 30), at(11)), (at(14), at(15)), (at(18), at(19))],
        HOURS,
    )
    assert load.window_minutes == 510
    assert load.busy_minutes == 120 + 60  # 9:00-11:00 and 14:00-15:00
    assert load.free_slots == ((at(11), at(14)), (at(15), at(17, 30)))
    assert load.free_minutes == 330


def test_free_time_today_starts_now_and_short_gaps_are_not_free() -> None:
    load = day_load(DAY, [(at(13), at(16)), (at(16, 20), at(17, 10))], HOURS, now=at(12, 45))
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
