import pytest

from cron2oncal import parse, sysd
from cron2oncal.cli import main
from cron2oncal.units import _uses, HARDENING, hardening_lines, service_unit, timer_findings

_probe = sysd.verify_units({"probe.service": '[Service]\nType=oneshot\nExecStart=/bin/sh -c "true"\n'})
needs_verify = pytest.mark.skipif(not _probe.ran, reason=f"systemd-analyze verify cannot run here: {_probe.note}")


def flagged(cmd):
    return [h[0].split("=")[0] for h in HARDENING if _uses(cmd, h[2], h[3])]


@pytest.mark.parametrize("cmd, expect", [
    ("/usr/local/bin/poll", []),                          # running a program from /usr is fine
    ("echo x > /tmp/log", ["PrivateTmp"]),
    ("tar czf /backup/etc.tgz /etc", ["ProtectSystem"]),
    ("nice -n 5 apt-get -y update", ["ProtectSystem"]),
    ("cd ~/site && make", ["ProtectHome"]),
    ("timeout 30s sudo -u app run", ["NoNewPrivileges"]),
    ("/opt/report --mode su", []),                        # 'su' as an argument is not a program
    ("flock -n /tmp/lock /opt/job", ["PrivateTmp"]),
    ("run --out=/tmp/x", ["PrivateTmp"]),
])
def test_command_heuristics(cmd, expect):
    assert flagged(cmd) == expect


def test_hints_are_all_commented_and_on_skips_flagged():
    hints = hardening_lines("echo x > /tmp/y", "hints")
    assert all(line.startswith("#") for line in hints)
    on = hardening_lines("echo x > /tmp/y", "on")
    active = [line for line in on if not line.startswith("#")]
    assert active == ["ProtectSystem=full", "ProtectHome=read-only", "NoNewPrivileges=yes"]
    assert any("not enabled" in line and "PrivateTmp" in line for line in on)


def test_service_unit_without_hardening_is_unchanged():
    assert "Sandboxing" not in service_unit("a", "true")
    assert "PrivateTmp=yes" in service_unit("a", "true", hardening="on")


def test_timer_findings_persistent_guidance():
    assert [f.code for f in timer_findings(parse("0 3 * * *"), False)] == ["C007"]
    assert timer_findings(parse("0 3 * * *"), True) == []
    assert [f.code for f in timer_findings(parse("*/5 * * * *"), True)] == ["C008"]
    assert timer_findings(parse("*/5 * * * *"), False) == []
    assert timer_findings(parse("0 * * * *"), False) == []  # hourly: neither
    assert [f.code for f in timer_findings(parse("0 9 * * mon-fri"), False)] == ["C007"]


def test_verify_units_reports_missing_tool(monkeypatch):
    monkeypatch.setattr(sysd.shutil, "which", lambda name: None)
    r = sysd.verify_units({"a.service": "[Service]\n"})
    assert not r.ran and "not found" in r.note


def test_cli_verify_note_when_tool_missing(monkeypatch, capsys):
    monkeypatch.setattr(sysd.shutil, "which", lambda name: None)
    assert main(["units", "0 3 * * *", "--name", "b", "--command", "true", "--verify-units"]) == 0
    assert "not verified" in capsys.readouterr().err


@needs_verify
def test_verify_units_accepts_generated_and_flags_broken():
    svc = service_unit("j", 'echo "a $HOME"', env={"X": "50%"}, hardening="on")
    assert sysd.verify_units({"j.service": svc}).problems == []
    bad = sysd.verify_units({"j.service": svc.replace("Type=oneshot", "Type=oneshot\nPrivateTmp=maybe")})
    assert bad.ran and bad.problems and bad.problems[0].startswith("j.service:")


@needs_verify
def test_cli_units_verify(capsys):
    assert main(["units", "*/5 * * * *", "--name", "poll", "--command", "/usr/local/bin/poll", "--persistent", "--hardening", "on", "--verify-units"]) == 0
    err = capsys.readouterr().err
    assert "C008" in err and "accepted poll.service, poll.timer" in err


@needs_verify
def test_cli_crontab_verify_and_outdir(tmp_path, capsys):
    tab = tmp_path / "tab"
    tab.write_text("0 3 * * * /usr/bin/backup\n*/10 * * * * echo hi > /tmp/x\n")
    assert main(["crontab", str(tab), "--outdir", str(tmp_path / "u"), "--hardening", "hints", "--verify-units"]) == 0
    out = capsys.readouterr().out
    assert out.count("verify: systemd-analyze") == 2 and "2 verified by systemd-analyze, 0 with verify findings" in out
    assert "#PrivateTmp=yes" in (tmp_path / "u" / "cron-2-echo.service").read_text()
