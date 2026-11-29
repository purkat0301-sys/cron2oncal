"""Do the generated unit files parse? `systemd-analyze --user verify` is the judge.

Random commands full of the characters that break naive conversions (quotes, backslashes, $, %,
semicolons, pipes, braces) are written into a .service/.timer pair for a random schedule.
This checks syntax only: it does not run anything and cannot tell whether the shell would
receive the command unchanged.   usage: python eval/units_verify.py [N] [seed]
"""
from __future__ import annotations

import random
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from oracle_eval import random_expr  # noqa: E402

from cron2oncal import parse, to_oncalendar  # noqa: E402
from cron2oncal.units import CommandError, service_unit, timer_unit  # noqa: E402

CHARS = list("abcxyz /._-=:") + ['"', "'", "\\", "$", "%", ";", "|", "&", ">", "<", "(", ")", "{", "}", "*", "?", "`", "#", "\\%", "$(date +\\%F)", "${HOME}", "\\\\", "\\n"]


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261129
    rng = random.Random(seed)
    ok = refused = bad = naive_bad = naive_total = 0
    shown = []
    with tempfile.TemporaryDirectory() as d:
        for i in range(n):
            cmd = "".join(rng.choice(CHARS) for _ in range(rng.randint(3, 25))).strip() or "true"
            sched = parse(random_expr(rng))
            try:
                svc = service_unit(f"j{i}", cmd)
            except CommandError:
                refused += 1
                continue
            p = Path(d)
            (p / f"j{i}.service").write_text(svc)
            naive = f'[Service]\nExecStart=/bin/sh -c "{cmd}"\n'  # control: no escaping at all
            (p / f"n{i}.service").write_text(naive)
            rn = subprocess.run(["systemd-analyze", "--user", "verify", f"n{i}.service"], cwd=d, capture_output=True, text=True)
            naive_total += 1
            naive_bad += rn.returncode != 0 or "ignoring" in rn.stderr or "Unbalanced" in rn.stderr
            (p / f"j{i}.timer").write_text(timer_unit(f"j{i}", to_oncalendar(sched)))
            r = subprocess.run(["systemd-analyze", "--user", "verify", f"j{i}.service", f"j{i}.timer"], cwd=d, capture_output=True, text=True)
            if r.returncode == 0 and "Unbalanced" not in r.stderr and "ignoring" not in r.stderr:
                ok += 1
            else:
                bad += 1
                shown.append((cmd, r.stderr.strip()[:200]))
    print(f"{n} random commands with random schedules, seed {seed}")
    print(f"  refused (unescaped % in the command): {refused}")
    print(f"  unit files accepted by systemd-analyze --user verify: {ok}")
    print(f"  rejected: {bad}")
    print(f"  control, same commands with no escaping at all: {naive_bad} of {naive_total} rejected (the judge can tell)")
    for c, e in shown[:3]:
        print(f"  e.g. {c!r}: {e}")


if __name__ == "__main__":
    main()
