"""Command line: convert, units, crontab, next, verify."""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from . import __version__, sysd
from .convert import lint, to_oncalendar
from .cron import CronError, parse
from .crontab import parse_crontab
from .units import CommandError, service_unit, slug, timer_findings, timer_unit


def _warn(findings, prefix="", file=None) -> None:
    for f in findings:
        print(f"{prefix}{f.level}: {f.code} {f.message}", file=file or sys.stderr)


def _start(value: str | None) -> dt.datetime:
    if value:
        return dt.datetime.fromisoformat(value).replace(second=0, microsecond=0)
    return dt.datetime.now().replace(second=0, microsecond=0)


def _fmt(t: dt.datetime) -> str:
    return t.strftime("%a %Y-%m-%d %H:%M")


def cmd_convert(a) -> int:
    try:
        s = parse(a.schedule)
    except CronError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    findings = lint(s)
    _warn(findings)
    if any(f.level == "error" for f in findings):
        return 1
    for line in to_oncalendar(s):
        print(line)
    return 0


def _verify(files: dict[str, str], outdir: Path | None, indent: str, out) -> tuple[bool, bool]:
    """(ran, ok). Prints one line, or one per problem."""
    res = sysd.verify_units(files, outdir)
    if not res.ran:
        print(f"{indent}note: unit files not verified: {res.note}", file=out)
        return False, True
    if res.problems:
        for p in res.problems:
            print(f"{indent}verify: {p}", file=out)
        return True, False
    print(f"{indent}verify: systemd-analyze {res.mode + ' ' if res.mode != 'system' else ''}verify accepted {', '.join(files)}", file=out)
    return True, True


def cmd_units(a) -> int:
    try:
        s = parse(a.schedule)
        service = service_unit(a.name, a.command, a.user, hardening=a.hardening)
    except (CronError, CommandError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    findings = lint(s)
    _warn(findings)
    if any(f.level == "error" for f in findings):
        return 1
    _warn(timer_findings(s, a.persistent))
    spec = to_oncalendar(s)
    timer = timer_unit(a.name, spec, a.persistent)
    print(f"# {a.name}.service\n{service}\n# {a.name}.timer\n{timer}", end="")
    if a.verify_units:
        _, ok = _verify({f"{a.name}.service": service, f"{a.name}.timer": timer}, None, "", sys.stderr)
        return 0 if ok else 1
    return 0


def cmd_crontab(a) -> int:
    text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text()
    jobs = parse_crontab(text, system=a.system)
    outdir = Path(a.outdir) if a.outdir else None
    bad = verified = rejected = 0
    for job in jobs:
        label = f"line {job.line}"
        if job.error or job.schedule is None:
            print(f"{label}: cannot convert: {job.error}")
            bad += 1
            continue
        findings = lint(job.schedule)
        spec = to_oncalendar(job.schedule)
        tz = job.env.get("CRON_TZ")
        name = f"cron-{job.line}-{slug(job.command)}"
        print(f"{label}: {job.schedule_text}")
        if any(f.level == "error" for f in findings):
            _warn(findings, prefix="  ", file=sys.stdout)
            bad += 1
            continue
        for sp in spec:
            print(f"  OnCalendar={sp}{' ' + tz if tz else ''}")
        _warn(findings + timer_findings(job.schedule, a.persistent), prefix="  ", file=sys.stdout)
        try:
            service = service_unit(name, job.command, job.user, job.env, hardening=a.hardening)
        except CommandError as e:
            print(f"  error: {e}")
            bad += 1
            continue
        timer = timer_unit(name, spec, a.persistent, tz)
        if outdir:
            outdir.mkdir(parents=True, exist_ok=True)
            (outdir / f"{name}.service").write_text(service)
            (outdir / f"{name}.timer").write_text(timer)
            print(f"  wrote {outdir / (name + '.service')} and {name}.timer")
        if a.verify_units:
            ran, ok = _verify({f"{name}.service": service, f"{name}.timer": timer}, outdir, "  ", sys.stdout)
            verified += ran
            rejected += not ok
    extra = f", {verified} verified by systemd-analyze, {rejected} with verify findings" if a.verify_units else ""
    print(f"{len(jobs)} job(s), {bad} not converted{extra}")
    return 1 if bad or rejected else 0


def cmd_next(a) -> int:
    try:
        s = parse(a.schedule)
    except CronError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    times = s.next_times(_start(a.start), a.count)
    for t in times:
        print(_fmt(t))
    return 0 if times else 1


def cmd_verify(a) -> int:
    if not sysd.available():
        print("error: systemd-analyze was not found; verify needs it", file=sys.stderr)
        return 2
    try:
        s = parse(a.schedule)
    except CronError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    start = _start(a.start)
    spec = to_oncalendar(s)
    mine = s.next_times(start, a.count)
    try:
        theirs = sysd.union_next(spec, start, a.count)
    except ValueError as e:
        print(f"error: systemd-analyze rejected the converted schedule: {e}", file=sys.stderr)
        return 1
    print(f"cron      {s.source}")
    for sp in spec:
        print(f"OnCalendar {sp}")
    print(f"after {_fmt(start)} (clock forced to UTC, no daylight saving)")
    print(f"{'cron rules (this tool)':<26}{'systemd-analyze calendar'}")
    for i in range(max(len(mine), len(theirs))):
        l = _fmt(mine[i]) if i < len(mine) else "-"
        r = _fmt(theirs[i]) if i < len(theirs) else "-"
        print(f"{l:<26}{r}{'' if l == r else '   <-- differs'}")
    ok = mine == theirs
    print("match" if ok else "MISMATCH")
    return 0 if ok else 1


def _unit_flags(p) -> None:
    p.add_argument("--verify-units", action="store_true",
                   help="run systemd-analyze verify on the generated files (--user unless root); skipped with a note if the host cannot run it")
    p.add_argument("--hardening", choices=["hints", "on"],
                   help="add sandboxing lines to [Service]: 'hints' writes them commented out, 'on' enables those the command does not obviously need to bypass")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cron2oncal", description="Convert crontab schedules to systemd OnCalendar= and verify them.")
    p.add_argument("--version", action="version", version=f"cron2oncal {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert", help="print OnCalendar= value(s) for a cron schedule")
    c.add_argument("schedule", help='e.g. "*/5 * * * *" or "@daily"')
    c.set_defaults(fn=cmd_convert)
    u = sub.add_parser("units", help="print a .service and a .timer for one job")
    u.add_argument("schedule")
    u.add_argument("--name", required=True)
    u.add_argument("--command", required=True)
    u.add_argument("--user")
    u.add_argument("--persistent", action="store_true", help="add Persistent=true (cron never catches up missed runs)")
    _unit_flags(u)
    u.set_defaults(fn=cmd_units)
    t = sub.add_parser("crontab", help="convert every job of a crontab file ('-' for stdin)")
    t.add_argument("file")
    t.add_argument("--system", action="store_true", help="/etc/crontab format: a user name before the command")
    t.add_argument("--outdir", help="write the unit files here")
    t.add_argument("--persistent", action="store_true")
    _unit_flags(t)
    t.set_defaults(fn=cmd_crontab)
    n = sub.add_parser("next", help="next run times by the cron rules")
    n.add_argument("schedule")
    n.add_argument("-n", "--count", type=int, default=5)
    n.add_argument("--from", dest="start", help="ISO time, default now")
    n.set_defaults(fn=cmd_next)
    v = sub.add_parser("verify", help="compare the cron rules with systemd-analyze on the converted value")
    v.add_argument("schedule")
    v.add_argument("-n", "--count", type=int, default=8)
    v.add_argument("--from", dest="start", help="ISO time, default now")
    v.set_defaults(fn=cmd_verify)
    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except BrokenPipeError:
        return 0
