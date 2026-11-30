# Roadmap

One meaningful update per week. Nothing is promised until it is in the CHANGELOG.

- **Week 1 (0.1.0):** convert, units, crontab, verify, next; measured against `systemd-analyze` and croniter.
- **Week 2 (0.2.0, 2026-11-30), done:** `systemd-analyze verify` of whole generated unit files when the host allows it; `Persistent=` guidance; sandboxing hints (`ProtectSystem=`, `PrivateTmp=`) as opt-in output.
- **Week 3:** `cron2oncal fromunits`: read `OnCalendar=` back to a cron schedule when one exists, and say when none does.
- **Week 4:** a documented, tested policy for daylight-saving changes (cron and systemd differ), with tests against `systemd-analyze` where it can be judged.
