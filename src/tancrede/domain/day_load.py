"""Meeting time against the working day, and the load level (SPEC §14), pure.

A day's load is the share of its working hours taken by meetings; leave, travel and
personal time shorten the working day, focus blocks stay free time; free slots are
what remains. With the task counts of `Workload`, it gives a level: normal, high or
overload, with the reasons that set it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import IntEnum

from tancrede.domain.calendar import TimeBlock, TimeKind

MIN_SLOT_MINUTES = 30  # shorter gaps between meetings are not offered as free time
WORK_DAYS_AHEAD = 5  # "the next 5 working days", today included
TIGHT_FREE_MINUTES = 120  # a task due today with less free time left = high load
SATURATED_DAYS_HIGH = 2  # saturated days among the next working days = high load
SOON_TASKS_HIGH = 4  # open tasks due within 7 days from which the load is high


@dataclass(frozen=True)
class WorkHours:
    """The working day and the meeting shares that make it busy or saturated."""

    start: time = time(9, 0)
    end: time = time(17, 30)
    busy: float = 0.50  # meetings on at least this share of the day = high load
    saturated: float = 0.75  # at least this share = saturated day

    @property
    def minutes(self) -> int:
        return _minutes(
            datetime.combine(date.min, self.end) - datetime.combine(date.min, self.start)
        )


@dataclass(frozen=True)
class DayLoad:
    day: date
    window_minutes: int  # working hours minus leave, travel and personal time
    busy_minutes: int  # meetings
    free_minutes: int  # today: from now on only; focus blocks included
    free_slots: tuple[tuple[datetime, datetime], ...]
    away_minutes: int = 0  # leave and travel
    personal_minutes: int = 0
    focus_slots: tuple[tuple[datetime, datetime], ...] = ()  # free time blocked to work

    @property
    def share(self) -> float:
        return self.busy_minutes / self.window_minutes if self.window_minutes else 0.0

    @property
    def off(self) -> bool:
        """No working time left in the day (leave, travel or personal all day)."""
        return self.window_minutes <= 0

    @property
    def focus_minutes(self) -> int:
        return sum(_minutes(end - begin) for begin, end in self.focus_slots)


type Interval = tuple[datetime, datetime]


def _minutes(delta: timedelta) -> int:
    return int(delta.total_seconds() // 60)


def _merge(intervals: Iterable[Interval], start: datetime, end: datetime) -> list[Interval]:
    """Clipped to [start, end], sorted, overlaps joined."""
    merged: list[Interval] = []
    for begin, finish in sorted((max(b, start), min(f, end)) for b, f in intervals):
        if finish <= begin:
            continue
        if merged and begin <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], finish))
        else:
            merged.append((begin, finish))
    return merged


def _total(intervals: Iterable[Interval]) -> int:
    return sum(_minutes(finish - begin) for begin, finish in intervals)


def _without(intervals: list[Interval], removed: list[Interval]) -> list[Interval]:
    """The parts of `intervals` outside `removed` (both merged)."""
    kept: list[Interval] = []
    for begin, finish in intervals:
        cursor = begin
        for cut_begin, cut_end in removed:
            if cut_end <= cursor or cut_begin >= finish:
                continue
            if cut_begin > cursor:
                kept.append((cursor, cut_begin))
            cursor = max(cursor, cut_end)
        if cursor < finish:
            kept.append((cursor, finish))
    return kept


def _within(intervals: list[Interval], slots: list[Interval]) -> list[Interval]:
    """The parts of `intervals` inside `slots` (both merged)."""
    return [
        (max(begin, slot_begin), min(finish, slot_end))
        for begin, finish in intervals
        for slot_begin, slot_end in slots
        if max(begin, slot_begin) < min(finish, slot_end)
    ]


def day_load(
    day: date,
    blocks: Iterable[TimeBlock],
    hours: WorkHours,
    now: datetime | None = None,
) -> DayLoad:
    """Meeting minutes inside the working hours of `day` (overlaps counted once) and the
    free slots left; for today, free time starts at `now`.

    Leave, travel and personal time leave the working day instead of counting as
    meetings; focus blocks stay free time, kept apart to be shown (SPEC §14).
    """
    start = datetime.combine(day, hours.start)
    end = datetime.combine(day, hours.end)
    by_kind: dict[TimeKind, list[Interval]] = {}
    for block in blocks:
        by_kind.setdefault(block.kind, []).append((block.start, block.end))
    away = _merge(by_kind.get(TimeKind.AWAY, []), start, end)
    personal = _without(_merge(by_kind.get(TimeKind.PERSONAL, []), start, end), away)
    absent = _merge([*away, *personal], start, end)
    meetings = _without(_merge(by_kind.get(TimeKind.MEETING, []), start, end), absent)
    taken = _merge([*meetings, *absent], start, end)
    cursor = start if now is None else min(max(start, now), end)
    slots: list[Interval] = []
    for begin, finish in [*taken, (end, end)]:
        if _minutes(begin - cursor) >= MIN_SLOT_MINUTES:
            slots.append((cursor, begin))
        cursor = max(cursor, finish)
    focus = _within(_merge(by_kind.get(TimeKind.FOCUS, []), start, end), slots)
    return DayLoad(
        day,
        hours.minutes - _total(absent),
        _total(meetings),
        _total(slots),
        tuple(slots),
        away_minutes=_total(away),
        personal_minutes=_total(personal),
        focus_slots=tuple(focus),
    )


def work_days(today: date, count: int = WORK_DAYS_AHEAD) -> list[date]:
    """Today, then the next Monday-to-Friday days, `count` days in all."""
    days = [today]
    current = today
    while len(days) < count:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days.append(current)
    return days


class LoadLevel(IntEnum):
    NORMAL = 0
    HIGH = 1
    OVERLOAD = 2


@dataclass(frozen=True)
class Reason:
    """Why the level is what it is: a translation key and its values."""

    key: str
    params: dict[str, object] = field(default_factory=dict[str, object])


@dataclass(frozen=True)
class LoadAssessment:
    level: LoadLevel
    reasons: tuple[Reason, ...]


def load_level(
    *,
    overdue: int,
    due_today: int,
    due_soon: int,
    weekly_limit: int,
    days: tuple[DayLoad, ...],
    hours: WorkHours,
) -> LoadAssessment:
    """The most serious rule wins; every rule that holds is given as a reason."""
    overload: list[Reason] = []
    high: list[Reason] = []
    if overdue:
        overload.append(Reason("load.overdue", {"count": overdue}))
    if due_soon > weekly_limit:
        overload.append(Reason("load.due_soon", {"count": due_soon}))
    elif due_soon >= SOON_TASKS_HIGH:
        high.append(Reason("load.due_soon", {"count": due_soon}))
    today = days[0] if days else None
    if today is not None:
        if today.share >= hours.saturated and (due_today or overdue):
            overload.append(Reason("load.saturated_today", _day_params(today)))
        elif today.share >= hours.busy:
            high.append(Reason("load.busy_today", _day_params(today)))
        if due_today and today.free_minutes < TIGHT_FREE_MINUTES:
            high.append(Reason("load.tight_today", {"count": due_today, **_day_params(today)}))
    saturated = sum(d.share >= hours.saturated for d in days)
    if saturated >= SATURATED_DAYS_HIGH:
        high.append(Reason("load.saturated_days", {"count": saturated, "days": len(days)}))
    if overload:
        return LoadAssessment(LoadLevel.OVERLOAD, (*overload, *high))
    if high:
        return LoadAssessment(LoadLevel.HIGH, tuple(high))
    return LoadAssessment(LoadLevel.NORMAL, ())


def _day_params(load: DayLoad) -> dict[str, object]:
    return {"busy": duration(load.busy_minutes), "free": duration(load.free_minutes)}


def duration(minutes: int) -> str:
    """`4 h 30`, `45 min`, `2 h`: the same in French and English."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest:02d}" if rest else f"{hours} h"
