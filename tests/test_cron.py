"""Shared tests for cron.py. Names come from the package, so the file is the same in every agent."""

import datetime as dt
import importlib
import time
from pathlib import Path

import pytest

PKG = next(p.parent.name for p in Path(__file__).resolve().parent.parent.glob("*/cron.py"))
cron = importlib.import_module(f"{PKG}.cron")


@pytest.fixture(autouse=True)
def utc():
    # A scoped patch. `monkeypatch.undo()` here would also revert the autouse fixtures that point
    # the state root and the repo at a temp dir.
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "UTC")
        time.tzset()
        yield
    time.tzset()


def at(y, mo, d, h=0, mi=0):
    return dt.datetime(y, mo, d, h, mi).astimezone()


def nf(expr, *when):
    return cron.next_fire(expr, at(*when))


# ---- parser ----------------------------------------------------------------

@pytest.mark.parametrize("expr", [
    "", "* * * *", "* * * * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "* * 32 * *", "* * * 0 *", "* * * 13 *",
    "* * * * 8", "a * * * *", "*/0 * * * *", "*/x * * * *", "5-1 * * * *", "1,,2 * * * *", "1- * * * *", "-1 * * * *",
    "*/-1 * * * *", "1.5 * * * *",
])
def test_parser_errors(expr):
    with pytest.raises(ValueError):
        cron.parse(expr)


def test_parser_sets():
    c = cron.parse("*/15 1,3,5-7 * 2-4 7")
    assert c.minutes == (0, 15, 30, 45)
    assert c.hours == (1, 3, 5, 6, 7)
    assert c.months == {2, 3, 4}
    assert c.dows == {0}  # 7 is Sunday
    assert c.dom_any and not c.dow_any


def test_step_from_a_start_runs_to_the_top():
    assert cron.parse("10/20 * * * *").minutes == (10, 30, 50)
    assert cron.parse("0 2-10/4 * * *").hours == (2, 6, 10)


def test_slot_id_roundtrip():
    t = at(2026, 3, 9, 7, 5)
    assert cron.slot_id(t) == "20260309T0705"
    assert cron.slot_time("20260309T0705") == t
    with pytest.raises(ValueError):
        cron.slot_time("nope")


# ---- next_fire -------------------------------------------------------------

def test_next_fire_is_strictly_after_and_aware():
    got = nf("0 7 * * *", 2026, 3, 9, 6, 59)
    assert got == at(2026, 3, 9, 7, 0) and got.tzinfo is not None
    assert nf("0 7 * * *", 2026, 3, 9, 7, 0) == at(2026, 3, 10, 7, 0)
    after = dt.datetime(2026, 3, 9, 6, 59, 59, 500, tzinfo=dt.timezone.utc)
    assert cron.next_fire("0 7 * * *", after) == at(2026, 3, 9, 7, 0)


def test_next_fire_steps_and_lists():
    assert nf("*/20 * * * *", 2026, 3, 9, 10, 21) == at(2026, 3, 9, 10, 40)
    assert nf("*/20 * * * *", 2026, 3, 9, 10, 41) == at(2026, 3, 9, 11, 0)
    assert nf("7 7,19 * * *", 2026, 3, 9, 8, 0) == at(2026, 3, 9, 19, 7)


def test_next_fire_ranges_on_weekdays():
    # 2026-03-13 is a Friday, 2026-03-14 a Saturday
    assert nf("30 9 * * 1-5", 2026, 3, 13, 10, 0) == at(2026, 3, 16, 9, 30)
    assert nf("30 9 * * 1-5", 2026, 3, 13, 9, 0) == at(2026, 3, 13, 9, 30)


def test_next_fire_month_and_year_rollover():
    assert nf("0 0 1 * *", 2026, 12, 15) == at(2027, 1, 1)
    assert nf("59 23 31 12 *", 2026, 12, 31, 23, 59) == at(2027, 12, 31, 23, 59)
    assert nf("0 0 31 * *", 2026, 2, 1) == at(2026, 3, 31)  # February has no 31st


def test_next_fire_leap_day():
    assert nf("0 0 29 2 *", 2026, 3, 1) == at(2028, 2, 29)


def test_next_fire_dom_or_dow_when_both_are_restricted():
    # the 15th, or any Monday. 2026-03-09 is a Monday.
    assert nf("0 8 15 * 1", 2026, 3, 8) == at(2026, 3, 9, 8, 0)
    assert nf("0 8 15 * 1", 2026, 3, 10) == at(2026, 3, 15, 8, 0)
    # a star day field means the other field alone decides
    assert nf("0 8 * * 1", 2026, 3, 10) == at(2026, 3, 16, 8, 0)
    assert nf("0 8 */2 * 1", 2026, 3, 10) == at(2026, 3, 23, 8, 0)  # odd days that are Mondays


def test_next_fire_never():
    with pytest.raises(ValueError):
        cron.next_fire("0 0 30 2 *", at(2026, 1, 1))


# ---- prev_fire -------------------------------------------------------------

def test_prev_fire_is_at_or_before():
    assert cron.prev_fire("0 7 * * *", at(2026, 3, 9, 7, 0)) == at(2026, 3, 9, 7, 0)
    assert cron.prev_fire("0 7 * * *", at(2026, 3, 9, 6, 59)) == at(2026, 3, 8, 7, 0)
    assert cron.prev_fire("0 0 1 * *", at(2026, 1, 15)) == at(2026, 1, 1)
    assert cron.prev_fire("0 0 30 2 *", at(2026, 1, 1)) is None


# ---- due_slot --------------------------------------------------------------

def test_due_slot_none_without_a_baseline():
    assert cron.due_slot("0 7 * * *", None, at(2026, 3, 9, 8)) is None


def test_due_slot_not_yet_due():
    last = cron.slot_id(at(2026, 3, 9, 7))
    assert cron.due_slot("0 7 * * *", last, at(2026, 3, 9, 23, 59)) is None
    assert cron.due_slot("0 7 * * *", last, at(2026, 3, 10, 6, 59)) is None


def test_due_slot_fires_once_per_slot():
    last = cron.slot_id(at(2026, 3, 8, 7))
    got = cron.due_slot("0 7 * * *", last, at(2026, 3, 9, 7, 0))
    assert got == "20260309T0700"
    assert cron.due_slot("0 7 * * *", got, at(2026, 3, 9, 7, 30)) is None


def test_due_slot_catch_up_returns_only_the_latest_missed_slot():
    last = cron.slot_id(at(2026, 3, 1, 7))
    assert cron.due_slot("0 7 * * *", last, at(2026, 3, 9, 12)) == "20260309T0700"
    assert cron.due_slot("*/10 * * * *", last, at(2026, 3, 9, 12, 34)) == "20260309T1230"


def test_due_slot_accepts_a_datetime_baseline():
    assert cron.due_slot("0 7 * * *", at(2026, 3, 9, 6), at(2026, 3, 9, 7, 5)) == "20260309T0700"
    assert cron.due_slot("0 7 * * *", at(2026, 3, 9, 7, 0), at(2026, 3, 9, 7, 5)) is None


def test_due_slot_rejects_bad_input():
    with pytest.raises(ValueError):
        cron.due_slot("bad", "20260309T0700", at(2026, 3, 9))
    with pytest.raises(ValueError):
        cron.due_slot("0 7 * * *", "yesterday", at(2026, 3, 9))


# ---- daylight saving -------------------------------------------------------

@pytest.fixture
def new_york(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()


def test_dst_spring_forward_gap(new_york):
    # 2026-03-08: 02:00 -> 03:00. A 02:30 job does not exist that day.
    last = "20260307T0230"
    assert cron.due_slot("30 2 * * *", last, dt.datetime(2026, 3, 8, 1, 59).astimezone()) is None
    got = cron.due_slot("30 2 * * *", last, dt.datetime(2026, 3, 8, 3, 0).astimezone())
    assert got == "20260308T0230"  # it fires once the clock passes the gap
    assert cron.due_slot("30 2 * * *", got, dt.datetime(2026, 3, 8, 12, 0).astimezone()) is None
    nxt = cron.next_fire("30 2 * * *", dt.datetime(2026, 3, 7, 12, 0).astimezone())
    assert nxt.hour == 3 and nxt.day == 8  # shifted into the valid hour
    assert cron.next_fire("30 2 * * *", nxt) == dt.datetime(2026, 3, 9, 2, 30).astimezone()


def test_dst_fall_back_fires_once(new_york):
    # 2026-11-01: 01:00-02:00 happens twice (fold 0 is EDT, fold 1 is EST).
    first = dt.datetime(2026, 11, 1, 1, 30, fold=0).astimezone()
    second = dt.datetime(2026, 11, 1, 1, 30, fold=1).astimezone()
    assert second - first == dt.timedelta(hours=1)
    got = cron.due_slot("30 1 * * *", "20261031T0130", first)
    assert got == "20261101T0130"
    assert cron.due_slot("30 1 * * *", got, second) is None  # the repeat hour does not refire
    assert cron.next_fire("30 1 * * *", second).day == 2


def test_dst_wall_clock_stays_put_across_the_change(new_york):
    nxt = cron.next_fire("0 7 * * *", dt.datetime(2026, 3, 7, 8, 0).astimezone())
    assert (nxt.day, nxt.hour) == (8, 7)
    assert nxt.utcoffset() == dt.timedelta(hours=-4)  # 07:00 EDT after the change
