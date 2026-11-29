"""Turn a parsed cron Schedule into systemd OnCalendar= lines, plus warnings."""
from __future__ import annotations

from dataclasses import dataclass

from .cron import Schedule, can_ever_run, days_in

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # systemd order; cron 0 is Sunday


@dataclass(frozen=True)
class Finding:
    code: str
    level: str  # "info" | "warn" | "error"
    message: str


def _items(values: list[int], lo: int, hi: int, fmt=None, steps: bool = True) -> str:
    """Compact list for systemd: `*`, `a/d`, `a..b` and comma lists."""
    fmt = fmt or (lambda v: str(v).zfill(2))
    vs = sorted(values)
    if vs == list(range(lo, hi + 1)):
        return "*"
    if steps and len(vs) >= 3:
        # `a/d` only for the plain "every d from the start of the field" shape: the odd shapes
        # (for example minute 0/26) skip a run at midnight in systemd-analyze 257, see docs/EVAL.md.
        d = vs[1] - vs[0]
        if d > 1 and vs[0] < d and (hi - lo + 1) % d == 0 and all(b - a == d for a, b in zip(vs, vs[1:])) and vs[-1] + d > hi:
            return f"{fmt(vs[0])}/{d}"
    out, i = [], 0
    while i < len(vs):
        j = i
        while j + 1 < len(vs) and vs[j + 1] == vs[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{fmt(vs[i])}..{fmt(vs[j])}")
        else:
            out.extend(fmt(v) for v in vs[i : j + 1])
        i = j + 1
    return ",".join(out)


def _weekdays(dows: frozenset) -> str:
    if len(dows) == 7:
        return ""
    order = sorted((d - 1) % 7 for d in dows)  # Mon=0 .. Sun=6
    return _items(order, 0, 6, lambda v: WEEKDAYS[v], steps=False)


def _line(s: Schedule, dow: str, dom: str) -> str:
    months = _items(sorted(s.months), 1, 12)
    time = f"{_items(sorted(s.hours), 0, 23)}:{_items(sorted(s.minutes), 0, 59)}:00"
    date = f"*-{months}-{dom}"
    return f"{dow + ' ' if dow else ''}{date} {time}"


def to_oncalendar(s: Schedule) -> list[str]:
    """OnCalendar= values that together fire exactly when the cron schedule does.

    More than one line is returned when cron's day-of-month OR day-of-week rule applies;
    systemd would AND them inside a single line.
    """
    dom_all = len(s.doms) == 31
    dow_all = len(s.dows) == 7
    dom_txt = _items(sorted(s.doms), 1, 31)
    if s.day_rule_is_or:
        if dom_all or dow_all:  # OR with "every day" is "every day"
            return [_line(s, "", "*")]
        return [_line(s, "", dom_txt), _line(s, _weekdays(s.dows), "*")]
    return [_line(s, _weekdays(s.dows), dom_txt)]


def lint(s: Schedule) -> list[Finding]:
    out: list[Finding] = []
    if s.day_rule_is_or:
        dom_all = len(s.doms) == 31
        dow_all = len(s.dows) == 7
        if dom_all or dow_all:
            which = "day-of-month" if dom_all else "day-of-week"
            out.append(Finding("C002", "warn", f"the {which} field covers every value but is not written '*', so cron treats both day fields as restricted and runs every day"))
        else:
            out.append(Finding("C001", "warn", "both day-of-month and day-of-week are restricted: cron runs on days matching EITHER; a single systemd line would need BOTH, so two OnCalendar lines are written"))
    for label, text in (("month", s.fields[3]), ("day-of-week", s.fields[4])) if s.fields else ():
        if any(ch.isalpha() for ch in text) and ("," in text or "-" in text):
            out.append(Finding("C006", "info", f"{label} uses names in a list or range ({text}); some crontab(5) pages say that is not allowed and cron versions differ, numbers are safer"))
    if not can_ever_run(s):
        out.append(Finding("C003", "error", "this schedule never runs: no listed day-of-month exists in the listed months"))
    elif not s.day_rule_is_or and len(s.doms) < 31 and max(s.doms) > 28:
        short = sorted(m for m in s.months if days_in(m) < max(s.doms))
        if short:
            out.append(Finding("C004", "info", f"day {max(s.doms)} does not exist in month(s) {','.join(map(str, short))}; the job skips those months (cron and systemd both do)"))
    for name, vals, size in (("minute", s.minutes, 60), ("hour", s.hours, 24)):
        if 1 < len(vals) < size:
            vs = sorted(vals)
            d = vs[1] - vs[0]
            if d > 1 and size % d != 0 and vs[0] == 0 and all(b - a == d for a, b in zip(vs, vs[1:])) and vs[-1] + d >= size:
                out.append(Finding("C005", "warn", f"step {d} does not divide {size}: the last gap of each {'hour' if name == 'minute' else 'day'} is only {size - vs[-1]} {name}(s)"))
    return out
