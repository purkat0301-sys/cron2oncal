"""0.2.0: are whole generated unit pairs (with --persistent and --hardening) accepted, and does
`--verify-units` report what systemd reports?   usage: python eval/verify_units_eval.py [N] [seed]

Judge: `systemd-analyze verify` (--user when not root), run once by the tool's own wrapper
(`sysd.verify_units`) and once directly here. As a control, a third of the pairs get one broken
line (a bad value for a sandboxing directive, a bad calendar, an unknown key); the wrapper must
flag every one of them, and the direct run must also see them.
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from oracle_eval import random_expr  # noqa: E402

from cron2oncal import parse, to_oncalendar  # noqa: E402
from cron2oncal.sysd import verify_units  # noqa: E402
from cron2oncal.units import CommandError, service_unit, timer_unit  # noqa: E402

WORDS = ["/usr/local/bin/report", "tar czf /backup/x.tgz /etc", "sudo -u app run", "echo ok > /tmp/out", "cd ~/site && make",
         "nice -n 10 apt-get -y update", "ping -c1 example.org", "flock -n /var/lock/j /opt/job", "rsync -a /data/ /mnt/b/",
         'echo "quoted $HOME"', "a=1; b='two' ; echo \\%", "find /var/log -mtime +7 -delete"]
BREAK = [("service", "ProtectSystem=fulll"), ("service", "PrivateTmp=maybe"), ("service", "NoSuchKey=1"),
         ("timer", "OnCalendar=*-*-* 25:00:00"), ("timer", "Persistent=perhaps")]


def direct(files: dict[str, str]) -> bool:
    """True when systemd-analyze prints nothing about the files and exits 0."""
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, text in files.items():
            (Path(d) / name).write_text(text)
            paths.append(str(Path(d) / name))
        mode = [] if os.geteuid() == 0 else ["--user"]
        r = subprocess.run(["systemd-analyze", *mode, "verify", "--man=no", *paths], capture_output=True, text=True)
        return r.returncode == 0 and not any(d in line for line in (r.stdout + r.stderr).splitlines())


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261130
    rng = random.Random(seed)
    c = Counter()
    for i in range(n):
        cmd = rng.choice(WORDS) + rng.choice(["", " && " + rng.choice(WORDS), " | logger"])
        sched = parse(random_expr(rng))
        hard = rng.choice([None, "hints", "on", "on"])
        pers = rng.random() < 0.5
        env = rng.choice([{}, {"PATH": "/usr/bin:/bin"}, {"GREETING": 'say "hi" 100%'}])
        try:
            svc = service_unit(f"j{i}", cmd, rng.choice([None, "backup"]), env, hardening=hard)
        except CommandError:
            c["refused (unescaped %)"] += 1
            continue
        tmr = timer_unit(f"j{i}", to_oncalendar(sched), pers, rng.choice([None, "UTC", "Asia/Shanghai"]))
        broken = rng.random() < 1 / 3
        if broken:
            where, line = rng.choice(BREAK)
            if where == "service":
                svc = svc.replace("Type=oneshot", "Type=oneshot\n" + line)
            else:
                tmr = tmr.replace("AccuracySec=1s", "AccuracySec=1s\n" + line)
        files = {f"j{i}.service": svc, f"j{i}.timer": tmr}
        res = verify_units(files)
        if not res.ran:
            print("verify could not run:", res.note)
            return 2
        ok_direct = direct(files)
        kind = "broken" if broken else "generated"
        c[f"{kind}: pairs"] += 1
        c[f"{kind}: --verify-units reports a problem"] += bool(res.problems)
        c[f"{kind}: direct systemd-analyze run finds a problem"] += not ok_direct
        c[f"{kind}: hardening {hard or 'off'}"] += 1
        if not broken and res.problems and c["shown"] < 3:
            c["shown"] += 1
            print("  e.g.", res.problems[:2])
    print(f"{n} random jobs, seed {seed}, systemd-analyze {'system' if os.geteuid() == 0 else '--user'} verify")
    for k in sorted(k for k in c if k != "shown"):
        print(f"  {k}: {c[k]}")


if __name__ == "__main__":
    main()
