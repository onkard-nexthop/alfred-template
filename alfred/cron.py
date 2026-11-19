"""Five-field cron: parser, `next_fire`, `prev_fire` and `due_slot`. Standard library only.

Fields: minute hour day-of-month month day-of-week. Each field takes `*`, a number, a range
`a-b`, a list of those, and `/step` on `*`, a number or a range. `a/step` runs from `a` to the
top of the field. Day-of-week runs 0-7 with 0 and 7 as Sunday. When both day fields are
restricted (neither starts with `*`) a day that matches either one counts, as in cron.

All times are local to the host zone. The schedule works in wall-clock time. A time that does
not exist (spring forward) fires at once when the clock passes it. A time that happens twice
(fall back) fires once.

A slot is one fire time. Its id is the local wall-clock minute as `YYYYMMDDTHHMM`
(`slot_id`, `slot_time`). The id is safe in a file name, so `sweep-<slot>.json` can claim a
slot with O_EXCL.

`due_slot(expr, last, now)` returns the id of the latest slot at or before `now` that is after
`last`, or None. `last` is a slot id, a datetime, or None. Several missed slots collapse into
the latest one. With `last` None there is no baseline, so the answer is None: the caller
records `slot_id(now)` as the baseline.
"""

from __future__ import annotations

import datetime as dt
from typing import NamedTuple

_LIMITS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_NAMES = ("minute", "hour", "day-of-month", "month", "day-of-week")
_MAX_DAYS = 366 * 9  # covers a Feb 29 schedule across a skipped leap year
SLOT_FORMAT = "%Y%m%dT%H%M"


class Cron(NamedTuple):
    minutes: tuple[int, ...]
    hours: tuple[int, ...]
    doms: frozenset[int]
    months: frozenset[int]
    dows: frozenset[int]  # 0 = Sunday
    dom_any: bool
    dow_any: bool


def _number(text: str, name: str, low: int, high: int) -> int:
    if not text.isdigit():
        raise ValueError(f"{name}: {text!r} is not a number")
    n = int(text)
    if not low <= n <= high:
        raise ValueError(f"{name}: {n} is outside {low}-{high}")
    return n


def _field(text: str, index: int) -> set[int]:
    low, high = _LIMITS[index]
    name = _NAMES[index]
    values: set[int] = set()
    for part in text.split(","):
        if not part:
            raise ValueError(f"{name}: empty item in {text!r}")
        base, slash, step_text = part.partition("/")
        step = 1
        if slash:
            step = _number(step_text, name, 1, high)
        if base == "*":
            start, end = low, high
        elif "-" in base:
            a, _, b = base.partition("-")
            start, end = _number(a, name, low, high), _number(b, name, low, high)
            if start > end:
                raise ValueError(f"{name}: range {base!r} runs backwards")
        else:
            start = _number(base, name, low, high)
            end = high if slash else start
        values.update(range(start, end + 1, step))
    return values


def parse(expr: str) -> Cron:
    """Parse a 5-field expression. Raises ValueError with a plain message."""
    fields = expr.split()
    if len(fields) != 5:
        raise ValueError(f"cron needs 5 fields, got {len(fields)}: {expr!r}")
    minutes, hours, doms, months, dows = (_field(f, i) for i, f in enumerate(fields))
    if 7 in dows:
        dows.add(0)
        dows.discard(7)
    return Cron(tuple(sorted(minutes)), tuple(sorted(hours)), frozenset(doms), frozenset(months),
                frozenset(dows), fields[2].startswith("*"), fields[4].startswith("*"))


def _wall(t: dt.datetime) -> dt.datetime:
    """Local wall-clock minute of `t`. A naive `t` is read as local time."""
    return t.astimezone().replace(tzinfo=None, second=0, microsecond=0)


def _day_ok(c: Cron, day: dt.date) -> bool:
    if day.month not in c.months:
        return False
    dom_ok = day.day in c.doms
    dow_ok = (day.weekday() + 1) % 7 in c.dows  # Python Monday=0, cron Sunday=0
    if c.dom_any or c.dow_any:
        return dom_ok and dow_ok
    return dom_ok or dow_ok


def _next(c: Cron, base: dt.datetime) -> dt.datetime:
    day = base.date()
    for _ in range(_MAX_DAYS):
        if _day_ok(c, day):
            for hour in c.hours:
                for minute in c.minutes:
                    cand = dt.datetime.combine(day, dt.time(hour, minute))
                    if cand > base:
                        return cand
        day += dt.timedelta(days=1)
    raise ValueError("cron never fires")


def _prev(c: Cron, base: dt.datetime) -> dt.datetime | None:
    day = base.date()
    for _ in range(_MAX_DAYS):
        if _day_ok(c, day):
            for hour in reversed(c.hours):
                for minute in reversed(c.minutes):
                    cand = dt.datetime.combine(day, dt.time(hour, minute))
                    if cand <= base:
                        return cand
        day -= dt.timedelta(days=1)
    return None


def next_fire(expr: str, after: dt.datetime) -> dt.datetime:
    """The first fire time strictly after `after`, as an aware datetime in the local zone."""
    return _next(parse(expr), _wall(after)).astimezone()


def prev_fire(expr: str, at: dt.datetime) -> dt.datetime | None:
    """The latest fire time at or before `at`, as an aware local datetime. None when there is none."""
    got = _prev(parse(expr), _wall(at))
    return got.astimezone() if got else None


def slot_id(t: dt.datetime) -> str:
    return _wall(t).strftime(SLOT_FORMAT)


def slot_time(slot: str) -> dt.datetime:
    """The aware local fire time of a slot id."""
    try:
        return dt.datetime.strptime(slot, SLOT_FORMAT).astimezone()
    except ValueError:
        raise ValueError(f"bad slot id {slot!r}") from None


def due_slot(expr: str, last: str | dt.datetime | None, now: dt.datetime) -> str | None:
    """The id of the latest slot in (last, now], or None. See the module docstring."""
    c = parse(expr)
    if last is None:
        return None
    since = dt.datetime.strptime(last, SLOT_FORMAT) if isinstance(last, str) else _wall(last)
    got = _prev(c, _wall(now))
    if got is None or got <= since:
        return None
    return got.strftime(SLOT_FORMAT)
