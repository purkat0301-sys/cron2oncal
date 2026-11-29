"""Parse five-field crontab schedules (Vixie / cronie rules) and evaluate them.

Written from the crontab(5) description, not copied from any implementation.
"""
from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass

MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
MONTH_NAMES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DOW_NAMES = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]


class CronError(ValueError):
    """The schedule is not a valid five-field crontab schedule."""


@dataclass(frozen=True)
class Schedule:
    source: str
    minutes: frozenset
    hours: frozenset
    doms: frozenset
    months: frozenset
    dows: frozenset  # 0 = Sunday .. 6 = Saturday (7 is folded into 0)
    dom_star: bool  # the day-of-month field starts with "*"
    dow_star: bool  # the day-of-week field starts with "*"
    fields: tuple = ()  # the five field texts as written

    @property
    def day_rule_is_or(self) -> bool:
        """crontab(5): if both day fields are restricted, a day matches when EITHER does."""
        return not (self.dom_star or self.dow_star)

    def day_matches(self, d: dt.date) -> bool:
        if d.month not in self.months:
            return False
        dom_ok = d.day in self.doms
        dow_ok = ((d.weekday() + 1) % 7) in self.dows
        if self.day_rule_is_or:
            return dom_ok or dow_ok
        return dom_ok and dow_ok

    def matches(self, t: dt.datetime) -> bool:
        return t.minute in self.minutes and t.hour in self.hours and self.day_matches(t.date())

    def next_times(self, after: dt.datetime, count: int = 5, horizon_years: int = 30) -> list[dt.datetime]:
        """The next `count` run times strictly after `after` (naive wall-clock time, no DST)."""
        after = after.replace(second=0, microsecond=0)
        out: list[dt.datetime] = []
        day = after.date()
        last = day + dt.timedelta(days=366 * horizon_years)
        hours = sorted(self.hours)
        minutes = sorted(self.minutes)
        while day <= last and len(out) < count:
            if self.day_matches(day):
                for h in hours:
                    for m in minutes:
                        t = dt.datetime(day.year, day.month, day.day, h, m)
                        if t > after:
                            out.append(t)
                            if len(out) == count:
                                return out
            day += dt.timedelta(days=1)
        return out


def _number(tok: str, names: list[str] | None, base: int, what: str) -> int:
    t = tok.lower()
    if names is not None and t in names:
        return names.index(t) + base
    if tok.isascii() and tok.isdigit():
        return int(tok)
    raise CronError(f"{what}: {tok!r} is not a number" + (" or name" if names else ""))


def _field(text: str, lo: int, hi: int, what: str, names: list[str] | None = None, name_base: int = 0) -> set[int]:
    if text == "":
        raise CronError(f"{what}: empty field")
    values: set[int] = set()
    for part in text.split(","):
        if part == "":
            raise CronError(f"{what}: empty element in {text!r}")
        rng, slash, step_s = part.partition("/")
        if slash:
            if not (step_s.isascii() and step_s.isdigit()) or int(step_s) == 0:
                raise CronError(f"{what}: bad step in {part!r}")
            step = int(step_s)
        else:
            step = 1
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            left, _, right = rng.partition("-")
            a = _number(left, names, name_base, what)
            b = _number(right, names, name_base, what)
            if a > b and not (names is DOW_NAMES and b == 0):  # cronie reads "5-0" as 5-7
                raise CronError(f"{what}: range {rng!r} runs backwards")
            if a > b:
                b = 7
        else:
            if slash:
                raise CronError(
                    f"{what}: {part!r} has a step but no range; Vixie cron rejects it. Write {rng}-{hi}/{step_s} or */{step_s}"
                )
            a = b = _number(rng, names, name_base, what)
        if a < lo or b > hi:
            raise CronError(f"{what}: {part!r} is outside {lo}-{hi}")
        values.update(range(a, b + 1, step))
    return values


def parse(expr: str) -> Schedule:
    """Parse "m h dom mon dow" or an @macro. Raises CronError."""
    text = " ".join(expr.split())
    if text.startswith("@"):
        if text.lower() == "@reboot":
            raise CronError("@reboot has no calendar time; use a service that is wanted by multi-user.target")
        if text.lower() not in MACROS:
            raise CronError(f"unknown macro {text!r}")
        text = MACROS[text.lower()]
    parts = text.split(" ")
    if len(parts) != 5:
        raise CronError(f"expected 5 fields (minute hour day-of-month month day-of-week), got {len(parts)}")
    mi, ho, dom, mon, dow = parts
    dows = _field(dow, 0, 7, "day-of-week", DOW_NAMES, 0)
    if 7 in dows:
        dows.discard(7)
        dows.add(0)
    return Schedule(
        source=" ".join(parts),
        minutes=frozenset(_field(mi, 0, 59, "minute")),
        hours=frozenset(_field(ho, 0, 23, "hour")),
        doms=frozenset(_field(dom, 1, 31, "day-of-month")),
        months=frozenset(_field(mon, 1, 12, "month", MONTH_NAMES, 1)),
        dows=frozenset(dows),
        dom_star=dom.startswith("*"),
        dow_star=dow.startswith("*"),
        fields=(mi, ho, dom, mon, dow),
    )


def can_ever_run(s: Schedule) -> bool:
    """True if some date in a 28-year window (one full weekday cycle, 2024-2051) matches."""
    d = dt.date(2024, 1, 1)
    end = dt.date(2051, 12, 31)
    one = dt.timedelta(days=1)
    while d <= end:
        if s.day_matches(d):
            return True
        d += one
    return False


def days_in(month: int) -> int:
    return calendar.monthrange(2024, month)[1]  # leap year: February has 29
