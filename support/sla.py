#!/usr/bin/env python3
"""SLA clock with business hours, holidays and "on hold" pauses (standard library only).

Support SLAs are not wall-clock: a P3 opened on Friday 17:30 with a 4-business-hour response
target is due Monday 12:30, not Friday 21:30. And time "waiting for customer" doesn't count.

    python3 support/sla.py "2026-12-11 17:30" P3
    from sla import due_dates, elapsed_minutes, BUSINESS
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class Calendar:
    """Working hours. `None` = 24x7."""
    start: time = time(9, 0)
    end: time = time(18, 0)
    workdays: tuple[int, ...] = (0, 1, 2, 3, 4)          # Monday = 0
    holidays: frozenset[date] = field(default_factory=frozenset)
    tz: ZoneInfo = IST

    def is_open(self, d: date) -> bool:
        return d.weekday() in self.workdays and d not in self.holidays

    def window(self, d: date) -> tuple[datetime, datetime]:
        return datetime.combine(d, self.start, self.tz), datetime.combine(d, self.end, self.tz)


# Example holiday list (India, 2026-2027 subset). Keep the real one in config, reviewed yearly.
HOLIDAYS = frozenset({date(2026, 1, 26), date(2026, 8, 15), date(2026, 10, 2), date(2026, 11, 9),
                      date(2026, 12, 25), date(2027, 1, 26)})
BUSINESS = Calendar(holidays=HOLIDAYS)
ALWAYS = None  # 24x7

# priority: (calendar, response minutes, resolution minutes)
SLA = {
    "P1": (ALWAYS, 15, 4 * 60),
    "P2": (ALWAYS, 30, 8 * 60),
    "P3": (BUSINESS, 4 * 60, 3 * 9 * 60),     # 4 business hours / 3 business days
    "P4": (BUSINESS, 9 * 60, 10 * 9 * 60),    # 1 business day / 10 business days
}


def _aware(t: datetime, cal: Calendar | None) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=cal.tz if cal else IST)


def add_business_minutes(start: datetime, minutes: float, cal: Calendar | None) -> datetime:
    """The moment when `minutes` of working time have passed after `start`."""
    start = _aware(start, cal)
    if cal is None:
        return start + timedelta(minutes=minutes)
    t, left = start.astimezone(cal.tz), timedelta(minutes=minutes)
    while True:
        d = t.date()
        if cal.is_open(d):
            open_, close = cal.window(d)
            if t < open_:
                t = open_
            if t < close:
                if t + left <= close:
                    return t + left
                left -= close - t
        t = datetime.combine(d + timedelta(days=1), time(0), cal.tz)


def business_minutes_between(a: datetime, b: datetime, cal: Calendar | None) -> float:
    """Working minutes in [a, b)."""
    a, b = _aware(a, cal), _aware(b, cal)
    if b <= a:
        return 0.0
    if cal is None:
        return (b - a).total_seconds() / 60
    total, d = 0.0, a.astimezone(cal.tz).date()
    while d <= b.astimezone(cal.tz).date():
        if cal.is_open(d):
            open_, close = cal.window(d)
            lo, hi = max(a, open_), min(b, close)
            if hi > lo:
                total += (hi - lo).total_seconds() / 60
        d += timedelta(days=1)
    return total


def elapsed_minutes(opened: datetime, until: datetime, cal: Calendar | None,
                    pauses: list[tuple[datetime, datetime]] = ()) -> float:
    """SLA time used: working minutes from opened to until, minus 'on hold' periods."""
    used = business_minutes_between(opened, until, cal)
    for p_start, p_end in pauses:
        lo, hi = max(_aware(p_start, cal), _aware(opened, cal)), min(_aware(p_end, cal), _aware(until, cal))
        used -= business_minutes_between(lo, hi, cal) if hi > lo else 0
    return max(used, 0.0)


def due_dates(opened: datetime, priority: str) -> dict[str, datetime]:
    cal, response, resolution = SLA[priority]
    return {"response_due": add_business_minutes(opened, response, cal),
            "resolution_due": add_business_minutes(opened, resolution, cal)}


def met(opened: datetime, done: datetime | None, priority: str, kind: str,
        pauses: list[tuple[datetime, datetime]] = (), now: datetime | None = None) -> bool:
    """Was the response/resolution target met? Open tickets are judged against `now`."""
    cal, response, resolution = SLA[priority]
    target = response if kind == "response" else resolution
    end = done or now
    if end is None:
        raise ValueError("open ticket needs `now`")
    return elapsed_minutes(opened, end, cal, pauses) <= target


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    opened = datetime.fromisoformat(sys.argv[1]).replace(tzinfo=IST)
    priority = sys.argv[2] if len(sys.argv) > 2 else "P3"
    cal, response, resolution = SLA[priority]
    print(f"{priority} opened {opened:%a %d %b %H:%M} IST ({'24x7' if cal is None else 'business hours'})")
    for name, due in due_dates(opened, priority).items():
        print(f"  {name:<15} {due.astimezone(IST):%a %d %b %H:%M} IST")


if __name__ == "__main__":
    main()
