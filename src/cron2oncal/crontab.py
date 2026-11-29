"""Read a crontab file: environment lines, comments and jobs."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .cron import MACROS, CronError, Schedule, parse

_ENV = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


@dataclass
class Job:
    line: int
    schedule_text: str
    command: str
    user: str | None = None
    env: dict = field(default_factory=dict)
    schedule: Schedule | None = None
    error: str | None = None


def parse_crontab(text: str, system: bool = False) -> list[Job]:
    """Jobs in file order. `system=True` reads /etc/crontab style lines (a user name before the command)."""
    env: dict[str, str] = {}
    jobs: list[Job] = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _ENV.match(line)
        if m and not line.split(None, 1)[0].startswith("@") and not re.match(r"^[\d*]", line):
            val = m.group(2).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            env[m.group(1)] = val
            continue
        toks = line.split(None, 1 if line.startswith("@") else 5)
        need = 2 if line.startswith("@") else 6
        if len(toks) < need:
            jobs.append(Job(no, line, "", env=dict(env), error="a job needs a schedule and a command"))
            continue
        sched_text = toks[0] if line.startswith("@") else " ".join(toks[:5])
        rest = toks[1] if line.startswith("@") else toks[5]
        user = None
        if system:
            parts = rest.split(None, 1)
            if len(parts) < 2:
                jobs.append(Job(no, sched_text, "", env=dict(env), error="a system crontab job needs a user and a command"))
                continue
            user, rest = parts
        job = Job(no, sched_text, rest.strip(), user=user, env=dict(env))
        try:
            job.schedule = parse(sched_text)
        except CronError as e:
            job.error = str(e)
        jobs.append(job)
    return jobs
