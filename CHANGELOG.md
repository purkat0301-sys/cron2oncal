# Changelog

Dates are Asia/Shanghai.

## [0.1.0] - 2026-11-29
- `cron2oncal convert` turns a five-field cron schedule or an `@macro` into one or more `OnCalendar=` lines.
- Cron's day-of-month OR day-of-week rule is kept: both day fields restricted gives two `OnCalendar=` lines (systemd would AND them in one line).
- `cron2oncal units` writes a `.service` and a `.timer` (command run through `/bin/sh -c`, `%` and `$` escaped, `AccuracySec=1s`); `cron2oncal crontab FILE` converts a whole crontab (`CRON_TZ`, `/etc/crontab` user column, `--outdir`).
- `cron2oncal verify` compares the cron rules with `systemd-analyze calendar` on the converted value; `cron2oncal next` prints run times.
- Lint codes C001 to C006 (OR rule, full-range day field, never runs, short months, steps that do not divide the hour or day, names in ranges).
- Measured against `systemd-analyze` and croniter (docs/EVAL.md).
