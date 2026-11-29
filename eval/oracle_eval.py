"""Compare three independent answers to "when does this cron schedule run?".

  mine     : cron2oncal's own evaluation of the cron rules
  systemd  : `systemd-analyze calendar` on the OnCalendar= lines cron2oncal wrote
  croniter : croniter 7.0.0, an independent cron implementation

Needs: systemd-analyze, croniter.   usage: python eval/oracle_eval.py [N] [seed]
"""
from __future__ import annotations

import datetime as dt
import random
import sys
from collections import Counter

from croniter import CroniterBadDateError, croniter

from cron2oncal import parse, to_oncalendar
from cron2oncal.cron import CronError, can_ever_run
from cron2oncal.sysd import union_next

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]


def element(rng, lo, hi, names=None, base=0):
    k = rng.random()
    if k < 0.30:
        return "*"
    if k < 0.35:
        return f"*/{rng.randint(2, max(2, (hi - lo) // 2))}"
    a = rng.randint(lo, hi)
    show = (lambda v: names[v - base] if 0 <= v - base < len(names) else str(v)) if names and rng.random() < 0.4 else str
    if k < 0.65:
        return show(a)
    a = min(a, hi - 1)  # ranges have two different ends; a-a is probed separately (PROBES)
    if k < 0.85:
        b = rng.randint(a + 1, hi)
        return f"{show(a)}-{show(b)}"
    if k < 0.93:
        b = rng.randint(a + 1, hi)
        return f"{a}-{b}/{rng.randint(2, 7)}"
    return f"{a}-{hi}/{rng.randint(2, 9)}"


def field(rng, lo, hi, names=None, base=0):
    if rng.random() < 0.7:
        return element(rng, lo, hi, names, base)
    return ",".join(element(rng, lo, hi, names, base) for _ in range(rng.randint(2, 3)))


def random_expr(rng):
    dom = field(rng, 1, 31)
    dow = field(rng, 0, 7, DAYS, 0)
    if rng.random() < 0.35:  # make the interesting day-rule cases common
        dom = rng.choice([str(rng.randint(1, 31)), f"{rng.randint(1, 10)},{rng.randint(11, 28)}", "1-31", "*/2", "13"])
        dow = rng.choice(["1", "5", "mon-fri", "0-6", "*/2", "7", "6,0"])
    return " ".join([field(rng, 0, 59), field(rng, 0, 23), dom, field(rng, 1, 12, MONTHS, 1), dow])


def explicit(s):
    """The same schedule with every field written as a plain list of numbers (plain * kept for the day fields)."""
    def lst(v):
        return ",".join(map(str, sorted(v)))
    mi, ho, dom, mon, dow = s.fields
    return " ".join([lst(s.minutes), lst(s.hours), "*" if dom == "*" else lst(s.doms), lst(s.months), "*" if dow == "*" else lst(s.dows)])


def star_semantics(s):
    """A day field that contains '*' without being exactly '*', next to a restricted day field."""
    dom, dow = s.fields[2], s.fields[4]
    return (("*" in dom and dom != "*" and dow != "*") or ("*" in dow and dow != "*" and dom != "*"))


PROBES = [
    ("single-value range", "0 13-13 * * *"),
    ("single-value range with a step", "0 16-16/4 * * *"),
    ("single-value month range with a step", "0 0 1 2-2/5 *"),
    ("day field 1-31 next to a weekday", "0 0 1-31 * 1"),
    ("day field */2 next to a weekday", "0 0 */2 * 1"),
    ("weekday 7", "0 0 * * 7"),
]


def probes():
    print("probes (first 3 runs after 2026-01-01 00:00, cron2oncal / croniter):")
    start = dt.datetime(2026, 1, 1)
    for label, expr in PROBES:
        mine = parse(expr).next_times(start, 3)
        it = croniter(expr, start)
        cr = [it.get_next(dt.datetime) for _ in range(3)]
        f = lambda xs: ", ".join(x.strftime("%m-%d %H:%M") for x in xs)
        print(f"  {label}: {expr!r}")
        print(f"      cron2oncal {f(mine)}")
        print(f"      croniter   {f(cr)}{'' if mine == cr else '   <-- differs'}")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261129
    rng = random.Random(seed)
    count = 12
    tally = Counter()
    examples: dict[str, list] = {}
    star_cases = Counter()
    seen = set()
    while tally["compared"] + tally["never"] < n:
        expr = random_expr(rng)
        if expr in seen:
            continue
        seen.add(expr)
        try:
            s = parse(expr)
        except CronError as e:
            tally["rejected by my parser"] += 1
            examples.setdefault("rejected", []).append((expr, str(e)))
            continue
        start = dt.datetime(2026, 1, 1) + dt.timedelta(minutes=rng.randrange(0, 3 * 365 * 24 * 60))
        specs = to_oncalendar(s)
        mine = s.next_times(start, count)
        try:
            sysd = union_next(specs, start, count)
        except ValueError as e:
            tally["systemd rejected our output"] += 1
            examples.setdefault("systemd rejected", []).append((expr, specs, str(e)))
            continue
        try:
            it = croniter(expr, start)
            cr = [it.get_next(dt.datetime) for _ in range(count)]
        except CroniterBadDateError:
            cr = []
        except Exception as e:  # croniter refuses some inputs
            tally["croniter rejected the expression"] += 1
            examples.setdefault("croniter rejected", []).append((expr, f"{type(e).__name__}: {e}"))
            continue
        if not can_ever_run(s):
            tally["never"] += 1
            tally["never: all three say never"] += int(not mine and not sysd and not cr)
            continue
        tally["compared"] += 1
        tally["mine == systemd"] += mine == sysd
        tally["mine == croniter"] += mine == cr
        tally["systemd == croniter"] += sysd == cr
        if mine != sysd:
            examples.setdefault("mine != systemd", []).append((expr, specs))
        if mine != cr:
            if star_semantics(s):
                kind = "day field with a * that is not just '*' (cron: AND, croniter: OR)"
            else:
                it2 = croniter(explicit(s), start)
                try:
                    cr2 = [it2.get_next(dt.datetime) for _ in range(count)]
                except CroniterBadDateError:
                    cr2 = []
                kind = "croniter reads the steps differently (agrees once written out)" if cr2 == mine else "UNEXPLAINED"
            star_cases[kind] += 1
            examples.setdefault("mine != croniter: " + kind, []).append(expr)
    print(f"{tally['compared'] + tally['never']} random schedules (seed {seed}), {count} next run times each")
    print(f"  never fire (Feb 30 and similar): {tally['never']}, all three agree on 'never': {tally['never: all three say never']}")
    print(f"  compared: {tally['compared']}")
    for k in ("mine == systemd", "mine == croniter", "systemd == croniter"):
        print(f"    {k:<22}{tally[k]} / {tally['compared']}")
    for k in ("rejected by my parser", "systemd rejected our output", "croniter rejected the expression"):
        print(f"  {k}: {tally[k]}")
    print(f"  mine != croniter in {sum(star_cases.values())} cases:")
    for k, v in sorted(star_cases.items()):
        print(f"    {v:>5}  {k}")
    for k, v in examples.items():
        print(f"  e.g. {k}: " + "; ".join(str(x) for x in v[:3]))
    probes()


if __name__ == "__main__":
    main()
