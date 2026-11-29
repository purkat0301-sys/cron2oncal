"""Write .service and .timer units for a converted job."""
from __future__ import annotations

import re


class CommandError(ValueError):
    """The cron command cannot be converted mechanically."""


def split_percent(command: str) -> str:
    """cron turns an unescaped % into a newline (and sends the rest to stdin). Refuse that; unescape \\%."""
    out, i = [], 0
    while i < len(command):
        c = command[i]
        if c == "\\" and command[i + 1 : i + 2] == "%":
            out.append("%")
            i += 2
            continue
        if c == "%":
            raise CommandError("the command has an unescaped %, which cron turns into a newline and standard input; convert it by hand")
        out.append(c)
        i += 1
    return "".join(out)


def exec_start(command: str) -> str:
    """ExecStart= that runs the command through /bin/sh -c, like cron does.

    systemd.service(5): inside double quotes `\\` and `"` need a backslash, `$` is `$$`, `%` is `%%`.
    """
    cmd = split_percent(command)
    esc = cmd.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$").replace("%", "%%")
    return f'/bin/sh -c "{esc}"'


def slug(text: str) -> str:
    base = text.split()[0].rsplit("/", 1)[-1] if text.split() else "job"
    s = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-.")
    return s or "job"


def service_unit(name: str, command: str, user: str | None = None, env: dict | None = None) -> str:
    lines = ["[Unit]", f"Description=cron job {name}", "", "[Service]", "Type=oneshot"]
    if user:
        lines.append(f"User={user}")
    for k, v in (env or {}).items():
        if k in ("CRON_TZ", "MAILTO"):
            continue
        esc = v.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
        lines.append(f'Environment="{k}={esc}"')
    lines.append(f"ExecStart={exec_start(command)}")
    return "\n".join(lines) + "\n"


def timer_unit(name: str, oncalendar: list[str], persistent: bool = False, tz: str | None = None) -> str:
    lines = ["[Unit]", f"Description=timer for cron job {name}", "", "[Timer]"]
    for spec in oncalendar:
        lines.append(f"OnCalendar={spec}{' ' + tz if tz else ''}")
    lines.append("AccuracySec=1s")
    if persistent:
        lines.append("Persistent=true")
    lines += ["", "[Install]", "WantedBy=timers.target"]
    return "\n".join(lines) + "\n"
