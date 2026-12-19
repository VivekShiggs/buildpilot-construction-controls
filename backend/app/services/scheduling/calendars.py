from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Set


class SchedulingError(ValueError):
    """Raised when the schedule graph or inputs cannot be scheduled."""


@dataclass
class CalendarSpec:
    """A working-day calendar.

    weekdays use Python conventions: Monday=0 .. Sunday=6.
    exceptions maps a date to True (extra working day) or False (non-working holiday).
    """

    id: str = ""
    name: str = "Standard"
    workweek: Set[int] = field(default_factory=lambda: {0, 1, 2, 3, 4})
    exceptions: Dict[date, bool] = field(default_factory=dict)
    hours_per_day: float = 8.0

    def is_working(self, day: date) -> bool:
        flag = self.exceptions.get(day)
        if flag is not None:
            return flag
        return day.weekday() in self.workweek

    def on_or_after(self, day: date) -> date:
        cursor = day
        # Guard against a calendar with no working days at all.
        for _ in range(3700):
            if self.is_working(cursor):
                return cursor
            cursor += timedelta(days=1)
        raise SchedulingError(f"Calendar '{self.name}' has no working days")

    def on_or_before(self, day: date) -> date:
        cursor = day
        for _ in range(3700):
            if self.is_working(cursor):
                return cursor
            cursor -= timedelta(days=1)
        raise SchedulingError(f"Calendar '{self.name}' has no working days")

    def next_working(self, day: date) -> date:
        return self.on_or_after(day + timedelta(days=1))

    def prev_working(self, day: date) -> date:
        return self.on_or_before(day - timedelta(days=1))

    def add_workdays(self, day: date, count: int) -> date:
        """Move ``count`` working days from ``day``.

        add_workdays(Mon, 0) == Mon; add_workdays(Mon, 1) == Tue (for Mon-Fri).
        Negative counts move backwards. The starting day is normalised first.
        """
        if count == 0:
            return self.on_or_after(day)
        cursor = self.on_or_after(day) if count > 0 else self.on_or_before(day)
        remaining = abs(count)
        step = 1 if count > 0 else -1
        while remaining > 0:
            cursor = (
                self.on_or_after(cursor + timedelta(days=1))
                if step > 0
                else self.on_or_before(cursor - timedelta(days=1))
            )
            remaining -= 1
        return cursor

    def diff_workdays(self, start: date, end: date) -> int:
        """Working days between two dates using add_workdays semantics."""
        if start == end:
            return 0
        if end > start:
            cursor = self.on_or_after(start)
            count = 0
            while cursor < end:
                cursor = self.on_or_after(cursor + timedelta(days=1))
                count += 1
            return count
        cursor = self.on_or_before(start)
        count = 0
        while cursor > end:
            cursor = self.on_or_before(cursor - timedelta(days=1))
            count -= 1
        return count

    def finish_for_start(self, start: date, duration: int) -> date:
        """Inclusive finish for a duration in working days. Milestones (0) finish on start."""
        start = self.on_or_after(start)
        if duration <= 0:
            return start
        return self.add_workdays(start, duration - 1)

    def start_for_finish(self, finish: date, duration: int) -> date:
        finish = self.on_or_after(finish)
        if duration <= 0:
            return finish
        return self.add_workdays(finish, -(duration - 1))

    def working_days_between_dates(self, start: date, end: date) -> List[date]:
        out: List[date] = []
        cursor = self.on_or_after(start)
        while cursor <= end:
            out.append(cursor)
            cursor = self.on_or_after(cursor + timedelta(days=1))
        return out


def standard_calendar() -> CalendarSpec:
    return CalendarSpec(id="standard", name="Standard (Mon-Fri, 8h)", workweek={0, 1, 2, 3, 4})


def calendar_from_model(cal) -> CalendarSpec:
    return CalendarSpec(
        id=cal.id,
        name=cal.name,
        workweek=set(cal.workweek or [0, 1, 2, 3, 4]),
        exceptions={row.exception_date: bool(row.is_working) for row in (cal.exceptions or [])},
        hours_per_day=float(cal.hours_per_day or 8.0),
    )
