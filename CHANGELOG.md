# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- `--verify-units` on `units` and `crontab`: runs `systemd-analyze verify` on the generated `.service` and `.timer` (with `--user` unless run as root). Every line systemd prints about the files is reported, including "ignoring" warnings that do not change its exit code. When the host cannot run it, a note says so and the exit code is not changed.
- `--hardening hints|on`: sandboxing lines for `[Service]` (`PrivateTmp=`, `ProtectSystem=full`, `ProtectHome=read-only`, `NoNewPrivileges=`). `hints` writes them commented out. `on` enables them, except those the command's text suggests it needs (for example `/tmp` in an argument, or `sudo`), which stay commented with the reason.
- `Persistent=` guidance: C007 (a job that runs at most daily, without `--persistent`) and C008 (`--persistent` on a job that runs more often than hourly).
- New eval `eval/verify_units_eval.py` (docs/EVAL.md section 3).

## [0.1.0] - 2026-11-29
- `cron2oncal convert` turns a five-field cron schedule or an `@macro` into one or more `OnCalendar=` lines.
- Cron's day-of-month OR day-of-week rule is kept: both day fields restricted gives two `OnCalendar=` lines (systemd would AND them in one line).
- `cron2oncal units` writes a `.service` and a `.timer` (command run through `/bin/sh -c`, `%` and `$` escaped, `AccuracySec=1s`); `cron2oncal crontab FILE` converts a whole crontab (`CRON_TZ`, `/etc/crontab` user column, `--outdir`).
- `cron2oncal verify` compares the cron rules with `systemd-analyze calendar` on the converted value; `cron2oncal next` prints run times.
- Lint codes C001 to C006 (OR rule, full-range day field, never runs, short months, steps that do not divide the hour or day, names in ranges).
- Measured against `systemd-analyze` and croniter (docs/EVAL.md).
