"""Move a due date that falls on a non-banking day to the next business day."""

from __future__ import annotations

from collections.abc import Collection
from datetime import date, timedelta


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month, day = divmod(h + el - 7 * m + 114, 31)
    return date(year, month, day + 1)


def bank_holidays(year: int) -> set[date]:
    """National holidays plus Carnival and Corpus Christi, when banks do not settle."""
    easter = _easter(year)
    fixed = ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))
    moving = (-48, -47, -2, 60)
    return {date(year, month, day) for month, day in fixed} | {
        easter + timedelta(days=offset) for offset in moving
    }


def next_business_day(day: date, extra_holidays: Collection[date] = ()) -> date:
    """Return the day itself when banks work on it, otherwise the next one that does."""
    while day.weekday() >= 5 or day in bank_holidays(day.year) or day in extra_holidays:
        day += timedelta(days=1)
    return day
