> **Your crontab says `30 4 1,15 * 5`. Translated naively to a systemd timer it fires on the 1st and 15th *only when they are Fridays*. Cron fires on the 1st, the 15th, *and* every Friday.**
> cron2oncal converts crontab schedules to systemd `OnCalendar=` lines without that trap, and checks every conversion against `systemd-analyze`. Zero dependencies.

<div align="center">

# cron2oncal

**Move cron jobs to systemd timers and prove the schedule did not change.**

[![CI](https://github.com/purkat0301-sys/cron2oncal/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/cron2oncal/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/crontab.svg" alt="cron2oncal converting a made-up crontab: schedules, warnings, a job that never runs and a command with an unescaped percent sign" width="900">

<sub>Real output on the made-up file <a href="examples/crontab">examples/crontab</a>, made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>.</sub>

</div>

---

## Why

`cron` and systemd timers read the day fields differently. In cron, when both day-of-month and day-of-week are restricted, a day matches if *either* does. In one systemd `OnCalendar=` line, the weekday and the date must *both* match. A straight rewrite changes the schedule without any error. Other traps are quieter: `%` in a cron command means "newline, then standard input", a day-of-month field written `1-31` is not a `*` and makes the job run every day, and `Feb 30` never runs at all.

cron2oncal knows these rules, writes the conversion that keeps cron's behaviour, tells you what it had to do, and can compare the result with systemd's own calendar calculator.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/cron2oncal

cron2oncal convert "30 4 1,15 * 5"                  # OnCalendar= lines (two here)
cron2oncal verify  "30 4 1,15 * 5"                  # compare with systemd-analyze
cron2oncal units   "0 3 * * *" --name backup --command "rsync -a /data/ /mnt/b/"
cron2oncal crontab /etc/crontab --system --outdir units/    # a whole crontab file
cron2oncal next    "0 9 * * mon-fri" -n 5           # next run times by the cron rules
cron2oncal crontab mycrontab --outdir units/ --verify-units --hardening hints   # check the files with systemd, add sandboxing hints
```

Exit codes: 0 converted, 1 something could not be converted (never runs, `%` in the command, mismatch), 2 bad input.

`verify` shows both lists side by side, so you can see they are the same:

<div align="center">
<img src="docs/verify.svg" alt="cron2oncal verify showing six run times from the cron rules and from systemd-analyze calendar, identical" width="760">
</div>

## What it does

| cron | written for systemd |
|---|---|
| `30 4 1,15 * 5` (OR rule) | two lines: `*-*-01,15 04:30:00` and `Fri *-*-* 04:30:00` |
| `0 0 */2 * 1` (a `*` field makes cron AND) | one line, date list and `Mon` together |
| `0 0 1-31 * 1` (full range is not `*`) | `*-*-* 00:00:00` plus warning C002: it runs every day |
| `*/26 * * * *` | `*:00,26,52:00` (see the systemd quirk in [docs/EVAL.md](docs/EVAL.md)) |
| `0 9 * * mon-fri` | `Mon..Fri *-*-* 09:00:00` |
| `@daily`, `@weekly`, ... | the matching line; `@reboot` is refused |
| `0 0 30 2 *` | refused: never runs (C003) |
| `date +%F` in a command | refused: cron would split it at the `%`; `\%` is turned into `%%` |

Lint codes: **C001** OR rule applied, **C002** a full-range day field that is not `*`, **C003** never runs, **C004** day 29 to 31 skips short months, **C005** a step that does not divide the hour or day (`*/7` minutes leaves a 4 minute gap), **C006** names in a range or list that some crons reject, **C007** a daily-or-rarer job without `Persistent=` (a run missed while the machine is off is skipped), **C008** `Persistent=` on a job that runs more often than hourly.

Generated units: `Type=oneshot`, the command run by `/bin/sh -c` as cron does, `AccuracySec=1s` (systemd's default allows a delay of up to a minute), optional `Persistent=true` (cron never catches up missed runs), `CRON_TZ` as a time zone on `OnCalendar=`.

- **`--verify-units`** runs `systemd-analyze verify` on the files it just wrote (`--user` unless you are root) and prints every line systemd reports about them, including "ignoring" warnings that systemd does not count as errors. If the host cannot run it (no systemd-analyze, or no permission for the system manager), you get a note and the exit code stays the same.
- **`--hardening hints`** adds `PrivateTmp=`, `ProtectSystem=full`, `ProtectHome=read-only` and `NoNewPrivileges=` to `[Service]` as comments with one line on what each blocks ([example](examples/backup.hardened.units.txt)). **`--hardening on`** enables them, but leaves one commented with the reason when the command's text suggests it needs that access (a `/tmp` or `/etc` argument, `~`, `sudo`, `ping`, ...). This is a word match, not an analysis of the command. Test a hardened job once before relying on it.

## What was measured

[docs/EVAL.md](docs/EVAL.md) has the method, the first-run problems and what is not covered.

<div align="center">
<img src="docs/eval.svg" alt="5000 random schedules: all conversions agree with systemd-analyze, croniter differs only in day fields containing a star; 375 generated unit files accepted; 666 of 666 generated unit pairs pass --verify-units and 334 of 334 broken ones are flagged" width="900">
</div>

- **Against `systemd-analyze calendar` (systemd 257):** 5000 random schedules, 12 run times each, 4997 compared (3 never run, all judges agree): **4997 of 4997 identical.**
- **Against croniter 7.0.0:** 4238 of 4997 identical. Every one of the 759 differences is a day field that contains `*` without being only `*` (like `*/2`) next to a restricted day field: croniter ORs them, this tool ANDs them, following cronie's source (read, not run). The day-rule choice therefore rests on that reading; check it on your own cron.
- **Unit files:** 375 random hostile commands in generated units, all accepted by `systemd-analyze --user verify`; the same commands unescaped are rejected 195 times, so the check can fail. Syntax only: it does not prove the shell receives the command unchanged.
- The eval found a real quirk: in systemd 257, a minute value written `0/26` skips the first run after midnight. cron2oncal avoids `a/d` unless the step divides the field.
- **0.2.0, whole unit pairs:** 1000 random jobs (hardening off, hints and on; `Persistent=` on and off; time zones; environment lines). All 666 generated pairs were accepted with no findings. In the 334 where one line was broken on purpose, `--verify-units` flagged all 334, as did a direct `systemd-analyze` run. The hardening heuristics themselves are not measured.
- Not measured: daylight saving, a real cron daemon, older systemd versions, real-world crontabs. The evals are not run in CI; 100 tests are, on Python 3.10 to 3.13, and they include comparisons against `systemd-analyze` (skipped if it is missing or cannot run).

## Limits

- Daylight-saving changes are not modelled: cron and systemd differ when the clock jumps, and `verify` runs with the clock in UTC.
- Five-field cron only (`@macros` included). No seconds, Quartz, Kubernetes or EventBridge syntax.
- Commands containing an unescaped `%` are not converted; do those by hand.
- Environment lines other than `CRON_TZ` and `MAILTO` become `Environment=`; `MAILTO` is dropped (systemd has no mail).

## Compared with other options

Found by GitHub search on 2026-11-29, not run: `systemd-cron` (a generator that runs real crontabs as timers, 169 stars), a few small crontab-to-unit converters, and several `OnCalendar` parsers. This tool is a converter plus a check against `systemd-analyze`; it is not a cron replacement.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
```

Dependencies are pinned in `requirements-dev.txt`, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
