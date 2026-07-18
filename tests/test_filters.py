from datetime import datetime

from app.filters import AR_TZ, humanize_age, is_past, time_in_range


def test_is_past():
    now = datetime(2026, 7, 15, 18, 0, tzinfo=AR_TZ)
    assert is_past("2026-07-15", "17:59", now)      # earlier today
    assert is_past("2026-07-14", "23:00", now)      # yesterday
    assert not is_past("2026-07-15", "18:01", now)  # later today
    assert not is_past("2026-07-16", "09:00", now)  # tomorrow
    assert not is_past("2026-07-15", "18:00", now)  # exact start = still enterable
    assert not is_past("bad-date", "18:00", now)    # malformed -> not past


def test_humanize_age():
    assert humanize_age(None) == ""
    assert humanize_age(0) == "recién"
    assert humanize_age(59) == "recién"
    assert humanize_age(60) == "hace 1 min"
    assert humanize_age(630) == "hace 10 min"
    assert humanize_age(3600) == "hace 1 h"
    assert humanize_age(7800) == "hace 2 h"


def test_normal_range():
    assert time_in_range("20:30", "20:00", "23:00")
    assert not time_in_range("19:59", "20:00", "23:00")
    assert not time_in_range("23:01", "20:00", "23:00")


def test_range_crossing_midnight():
    # 22:00-02:00: matches late evening and early morning, not midday
    assert time_in_range("23:30", "22:00", "02:00")
    assert time_in_range("01:00", "22:00", "02:00")
    assert not time_in_range("12:00", "22:00", "02:00")
    assert not time_in_range("21:59", "22:00", "02:00")


def test_no_limits():
    assert time_in_range("00:00", None, None)
    assert time_in_range("15:00", "", "")
    # only lower bound
    assert time_in_range("20:00", "18:00", None)
    assert not time_in_range("17:59", "18:00", None)
    # only upper bound
    assert time_in_range("17:59", None, "18:00")
    assert not time_in_range("18:01", None, "18:00")


def test_exact_edges_inclusive():
    assert time_in_range("20:00", "20:00", "23:00")
    assert time_in_range("23:00", "20:00", "23:00")
    # crossing midnight: edges also inclusive
    assert time_in_range("22:00", "22:00", "02:00")
    assert time_in_range("02:00", "22:00", "02:00")
