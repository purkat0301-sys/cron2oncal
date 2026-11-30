"""Ask `systemd-analyze calendar` when an OnCalendar= value fires (the oracle)."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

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


@dataclass
class VerifyResult:
    ran: bool
    problems: list[str] = field(default_factory=list)
    note: str = ""
    mode: str = ""


def verify_units(files: dict[str, str], directory: Path | None = None) -> VerifyResult:
    """Run `systemd-analyze verify` on unit files (name -> text).

    As root the system manager's rules are used; otherwise `--user`, which is what an
    unprivileged host allows. Any line systemd prints about one of the files is a problem,
    including "ignoring" warnings (systemd skips such a line but still exits 0).
    If systemd-analyze is missing or cannot run on this host, ``ran`` is False and ``note`` says why.
    """
    exe = shutil.which("systemd-analyze")
    if not exe:
        return VerifyResult(False, note="systemd-analyze was not found")
    mode = [] if os.geteuid() == 0 else ["--user"]
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(directory) if directory else Path(tmp)
        d.mkdir(parents=True, exist_ok=True)
        paths = []
        for name, text in files.items():
            p = (d / name).resolve()
            if directory is None or not p.exists() or p.read_text() != text:
                p.write_text(text)
            paths.append(p)
        try:
            r = subprocess.run([exe, *mode, "verify", "--man=no", *map(str, paths)], capture_output=True, text=True,
                               env={**os.environ, "LC_ALL": "C", "SYSTEMD_LOG_COLOR": "0"}, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            return VerifyResult(False, note=f"systemd-analyze could not run: {e}")
        text = (r.stderr + r.stdout).strip()
        mine = []
        for line in text.splitlines():
            for p in paths:
                if line.startswith(str(p)):
                    mine.append(p.name + line[len(str(p)):])
                    break
                if str(p) in line:
                    mine.append(line.replace(str(p), p.name))
                    break
        if r.returncode != 0 and not mine:
            first = text.splitlines()[0] if text else f"exit code {r.returncode}"
            return VerifyResult(False, note=f"systemd-analyze verify cannot run on this host ({first})", mode=" ".join(mode) or "system")
        return VerifyResult(True, mine, mode=" ".join(mode) or "system")
