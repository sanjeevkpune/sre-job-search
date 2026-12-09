import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sla import BUSINESS, IST, add_business_minutes, business_minutes_between, due_dates, elapsed_minutes, met  # noqa: E402


def t(s):
    return datetime.fromisoformat(s).replace(tzinfo=IST)


def test_friday_evening_p3_response_is_monday():
    # Fri 11 Dec 2026 17:30 + 4 business hours = 30 min Friday + 3.5 h Monday -> Mon 12:30
    assert due_dates(t("2026-12-11 17:30"), "P3")["response_due"] == t("2026-12-14 12:30")


def test_opened_before_hours_starts_at_nine():
    assert add_business_minutes(t("2026-12-14 06:00"), 60, BUSINESS) == t("2026-12-14 10:00")


def test_holiday_is_skipped():
    # Thu 24 Dec 17:00 + 2h -> 1h Thursday, Fri 25 Dec holiday, weekend -> Mon 28 Dec 10:00
    assert add_business_minutes(t("2026-12-24 17:00"), 120, BUSINESS) == t("2026-12-28 10:00")


def test_p1_is_24x7():
    assert due_dates(t("2026-12-12 23:50"), "P1")["response_due"] == t("2026-12-13 00:05")


def test_business_minutes_between():
    assert business_minutes_between(t("2026-12-11 17:00"), t("2026-12-14 10:00"), BUSINESS) == 120
    assert business_minutes_between(t("2026-12-14 10:00"), t("2026-12-14 09:00"), BUSINESS) == 0


def test_on_hold_time_does_not_count():
    opened, done = t("2026-12-14 09:00"), t("2026-12-14 15:00")      # 6 working hours
    hold = [(t("2026-12-14 10:00"), t("2026-12-14 13:00"))]          # 3 h waiting for customer
    assert elapsed_minutes(opened, done, BUSINESS, hold) == 180
    assert met(opened, done, "P3", "response", hold)                  # 3 h <= 4 h
    assert not met(opened, done, "P3", "response")                    # 6 h > 4 h without the pause


def test_open_ticket_needs_now():
    with pytest.raises(ValueError):
        met(t("2026-12-14 09:00"), None, "P2", "resolution")
    assert not met(t("2026-12-14 09:00"), None, "P2", "resolution", now=t("2026-12-14 18:00"))
