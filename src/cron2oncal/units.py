"""Write .service and .timer units for a converted job."""
from __future__ import annotations

import datetime as dt
import re

from .convert import Finding
from .cron import Schedule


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


# (directive, what it does, paths and programs in a command that suggest it would break the job, why)
HARDENING = [
    ("PrivateTmp=yes", "own /tmp and /var/tmp, removed after the run", ("/tmp", "/var/tmp"), (),
     "the command uses /tmp or /var/tmp; files there would not be shared with other programs"),
    ("ProtectSystem=full", "/usr, /boot, /efi and /etc become read-only", ("/etc", "/usr", "/boot"), ("apt", "apt-get", "dnf", "yum", "certbot"),
     "the command touches /etc, /usr or /boot, or updates packages"),
    ("ProtectHome=read-only", "/home, /root and /run/user become read-only", ("/home", "/root", "~", "$HOME", "${HOME}"), (),
     "the command uses a home directory"),
    ("NoNewPrivileges=yes", "sudo, su and setuid programs can no longer gain privileges", (), ("sudo", "su", "doas", "pkexec", "ping", "crontab", "passwd"),
     "the command runs a program that needs setuid (sudo, su, ping, crontab ...)"),
]


WRAPPERS = {"env", "nice", "nohup", "exec", "time", "ionice", "timeout", "flock", "chronic"}


def _segments(command: str) -> list[list[str]]:
    """Rough shell split: one token list per simple command (split at ; | & ( ) ` and $( )."""
    out = []
    for seg in re.split(r"\$\(|[;|&()`\n]+", command):
        toks = [t.strip("'\"") for t in seg.split()]
        toks = [t for t in toks if t]
        if toks:
            out.append(toks)
    return out


def _uses(command: str, paths: tuple, programs: tuple) -> bool:
    """Programs are matched at command position (after wrappers like nice or env);
    paths only as arguments or redirection targets, since running a program from /usr is fine."""
    for toks in _segments(command):
        i = 0
        while i < len(toks) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[i]):
            i += 1  # VAR=value prefixes
        while i < len(toks):
            prog = toks[i].rsplit("/", 1)[-1]
            if prog in programs:
                return True
            if prog in WRAPPERS or prog == "sudo":
                i += 1  # skip the wrapper's options, numbers and VAR=value arguments
                while i < len(toks) and (toks[i].startswith("-") or re.fullmatch(r"[0-9.]+[smhd]?", toks[i])
                                         or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[i])):
                    i += 1
                continue
            break
        for t in toks[1:]:
            t = t.lstrip("<>0123456789&=")
            if any(t == p or t.startswith(p + "/") or (p in ("~", "$HOME", "${HOME}") and t.startswith(p)) for p in paths):
                return True
            if "=" in t and any(t.split("=", 1)[1].startswith(p) for p in paths):
                return True
    return False


def hardening_lines(command: str, mode: str) -> list[str]:
    """Sandboxing directives for [Service].

    mode "hints": every directive commented out, to review and enable by hand.
    mode "on": directives written active, except those the command's text suggests would break it,
    which stay commented with the reason. The check is a word match, not an analysis of the command.
    """
    out = [f"# Sandboxing (cron2oncal --hardening {mode}). Each line can break a job that relies on what it blocks."]
    for directive, what, paths, programs, why in HARDENING:
        hit = _uses(command, paths, programs)
        reason = (f"; not enabled: {why}" if mode == "on" else f"; note: {why}") if hit else ""
        out.append(f"# {directive.split('=')[0]}: {what}{reason}")
        out.append(directive if mode == "on" and not hit else f"#{directive}")
    return out


def timer_findings(s: Schedule, persistent: bool) -> list[Finding]:
    """Persistent= guidance from the gaps between runs (no DST, fixed reference date)."""
    runs = s.next_times(dt.datetime(2026, 1, 1), 25)
    if len(runs) < 2:
        return []
    gap = min(b - a for a, b in zip(runs, runs[1:]))
    if not persistent and gap >= dt.timedelta(days=1):
        return [Finding("C007", "info", "runs at most once a day; a run missed while the machine is off is skipped, as with cron. "
                                        "--persistent (Persistent=true) runs it once at the next boot instead")]
    if persistent and gap < dt.timedelta(hours=1):
        mins = int(gap.total_seconds() // 60)
        return [Finding("C008", "info", f"Persistent=true on a job that runs every {mins} minute(s): after downtime it adds one "
                                        "catch-up run at boot, which is rarely useful for frequent jobs")]
    return []


def service_unit(name: str, command: str, user: str | None = None, env: dict | None = None, hardening: str | None = None) -> str:
    lines = ["[Unit]", f"Description=cron job {name}", "", "[Service]", "Type=oneshot"]
    if user:
        lines.append(f"User={user}")
    for k, v in (env or {}).items():
        if k in ("CRON_TZ", "MAILTO"):
            continue
        esc = v.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
        lines.append(f'Environment="{k}={esc}"')
    lines.append(f"ExecStart={exec_start(command)}")
    if hardening:
        lines += hardening_lines(command, hardening)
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
