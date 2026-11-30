# How cron2oncal was measured

Raw output: [eval-output.txt](eval-output.txt). Scripts: [eval/](../eval) (needs `systemd-analyze` and, for the first one, `croniter` 7.0.0; not run in CI, but a smaller systemd comparison is part of the test suite).

Three judges, none of them written by me:

| judge | what it answers |
|---|---|
| `systemd-analyze calendar` (systemd 257) | when does this `OnCalendar=` value fire? |
| `croniter` 7.0.0 | when does this cron schedule fire? (an independent cron implementation) |
| `systemd-analyze --user verify` | does systemd accept this unit file? |

I also read `entry.c` and `cron.c` of cronie (not run, not copied) to settle how the day-of-month/day-of-week rule treats `*`; that part is a reading of source, not a measurement.

## 1. Does the converted `OnCalendar=` fire when cron does? (`eval/oracle_eval.py`)

5000 random schedules (seed 20261129): lists, ranges, steps, month and weekday names, weekday 7, and many day-of-month/day-of-week combinations (about a third are forced to be those, so day-rule cases are over-represented). For each one, 12 run times after a random start in 2026 to 2028 are computed three ways: by this tool's own evaluation of the cron rules, by `systemd-analyze` on the lines this tool wrote, and by croniter. The clock is forced to UTC, so daylight saving plays no part.

- 3 schedules never fire (Feb 30 and similar): all three say "never".
- **4997 / 4997: the converted `OnCalendar=` lines fire exactly when this tool's cron rules say.** This is the check of the converter, with systemd as the judge.
- 4238 / 4997 agree with croniter. **All 759 differences are the same thing**: a day field that contains `*` but is not exactly `*` (for example `*/2`, or `thu,*`) next to a restricted other day field. croniter ORs the two day fields; this tool ANDs them, because cronie sets its "star" flag when a day field *starts* with `*` and then requires both fields to match. That is a reading of cronie's source, not a run of a cron daemon, and the Debian `crontab(5)` page only says "(ie, aren't *)". If you rely on `*/2` next to a weekday, test it on your cron.
- With the day-star cases set aside, croniter and this tool agree on every remaining schedule. A first run showed more croniter differences; they are single-value ranges (`13-13`, `16-16/4`, `2-2/5`), which croniter reads as `*` or as a wider step. They are listed as probes at the end of the output instead of being counted in the random schedules.

The labels for "what cron means" are therefore croniter's (independent) plus my reading of cronie; the systemd side is fully independent.

## 2. Do the generated unit files parse? (`eval/units_verify.py`)

500 random shell commands made of quotes, backslashes, `$`, `%`, `;`, `|`, braces and so on, each in a generated `.service` and `.timer`. 125 are refused up front (an unescaped `%`, which cron turns into a newline and standard input); the other 375 are accepted by `systemd-analyze --user verify`, 0 rejected. As a control, the same commands with no escaping at all are rejected 195 of 375 times, so the judge notices.

This is a syntax check. It cannot say that the shell receives the command unchanged; the quoting rules are covered by unit tests that encode my reading of `systemd.syntax(7)`.

## 3. Whole unit pairs and `--verify-units` (0.2.0, `eval/verify_units_eval.py`)

1000 random jobs (seed 20261130, run once; seed 1 with 200 jobs was the development run). Each has a command built from 12 fragments: paths in /tmp, /etc and home, `sudo`, `apt-get`, quotes, `$HOME`, `\%`. Each also has a random schedule, hardening off, `hints` or `on`, `Persistent=` on or off, a time zone or none, and an optional environment line containing `"` and `%`. The `.service` and `.timer` are checked as a pair.

In a third of the pairs, one line is broken on purpose (`ProtectSystem=fulll`, `PrivateTmp=maybe`, an unknown key, hour 25 in `OnCalendar=`, `Persistent=perhaps`). The tool's wrapper (`sysd.verify_units`, which is what `--verify-units` runs) and a separate direct call of `systemd-analyze --user verify` both judge each pair.

| | pairs | wrapper reports a problem | direct run finds a problem |
|---|---:|---:|---:|
| generated as is | 666 | 0 | 0 |
| one line broken on purpose | 334 | 334 | 334 |

Run as a normal user, so `--user` mode. As root, the system manager's checks are stricter (for example on `User=`); that was not run. systemd accepts most of the broken lines with exit code 0 and only prints "ignoring". That is why the wrapper treats any line about the files as a finding and does not rely on the exit code.

What this does not show: whether a hardened job still works. `--hardening on` decides from the command text (paths in arguments, programs at command position) and that decision has only unit tests, written by me.

## What went wrong on the first runs

- First oracle run (300 schedules): one converted output was rejected by systemd (`Wed/2`) and one differed in run times (the `0/26` case below). systemd does not allow a step in a weekday list; the converter now never writes one.
- The same run found one real systemd quirk. A minute list written as `0/26` (0, 26 and 52) skips the first run after midnight in systemd 257 (`*:5/26` skips `00:05` the same way); the explicit list `0,26,52` is correct. The converter now writes `a/d` only for the plain shape "every d from the start, d divides the field size" (for example `*/5`) and writes explicit lists otherwise. After the change all 5000 agree. It was only seen on systemd 257.13.
- Three mismatches in the 600-schedule run were my own: the evaluation looked only 9 years ahead, so a yearly schedule could not produce 12 run times. The horizon is now 30 years.
- The first croniter comparison (2000 schedules) disagreed on about a third of them; most of that was my generator producing single-value ranges, now moved to the probes.

## Not covered

- Daylight saving. Every comparison runs with the clock in UTC; cron and systemd behave differently when the clock jumps, and this tool does not model it.
- A real cron daemon. The day rule follows cronie's source, but nothing was run against `cron`, `cronie` or `busybox crond`.
- Older systemd versions; the `a/d` quirk above may or may not exist in them. Time zone suffixes in `OnCalendar=` need a systemd that supports them (tested with 257).
- The meaning of the generated commands, whether a sandboxed (`--hardening`) job still does its work, overlapping runs (cron starts a second copy, a oneshot service is not started again while it runs), and mail (`MAILTO`).
- Seconds fields, `@reboot`, Quartz, Kubernetes and EventBridge syntaxes.
- Real-world crontabs: no corpus was used, only generated schedules and the made-up files in `examples/`.
