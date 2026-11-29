"""Ask `systemd-analyze calendar` when an OnCalendar= value fires (the oracle)."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess

_TIME = re.compile(r"(?:Next elapse|Iteration #\d+):\s+\S+\s+(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")


class SystemdMissing(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("systemd-analyze") is not None


def next_times(spec: str, after: dt.datetime, count: int) -> list[dt.datetime]:
    """Times systemd says `spec` fires after `after`. The clock is forced to UTC so DST plays no part."""
    exe = shutil.which("systemd-analyze")
    if not exe:
        raise SystemdMissing("systemd-analyze was not found")
    r = subprocess.run(
        [exe, "calendar", f"--base-time={after:%Y-%m-%d %H:%M:%S}", f"--iterations={count}", spec],
        capture_output=True,
        text=True,
        env={**os.environ, "TZ": "UTC", "LC_ALL": "C"},
        timeout=30,
    )
    if r.returncode != 0:
        raise ValueError(r.stderr.strip() or r.stdout.strip() or "systemd-analyze failed")
    return [dt.datetime.strptime(m, "%Y-%m-%d %H:%M:%S") for m in _TIME.findall(r.stdout)]


def union_next(specs: list[str], after: dt.datetime, count: int) -> list[dt.datetime]:
    seen: set[dt.datetime] = set()
    for sp in specs:
        seen.update(next_times(sp, after, count))
    return sorted(seen)[:count]
