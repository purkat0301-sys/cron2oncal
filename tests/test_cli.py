import shutil

import pytest

from cron2oncal import sysd
from cron2oncal.cli import main

needs_systemd = pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systemd-analyze not installed")


def test_convert(capsys):
    assert main(["convert", "30 4 1,15 * 5"]) == 0
    cap = capsys.readouterr()
    assert cap.out.splitlines() == ["*-*-01,15 04:30:00", "Fri *-*-* 04:30:00"]
    assert "C001" in cap.err


def test_convert_errors(capsys):
    assert main(["convert", "61 * * * *"]) == 2
    assert "error:" in capsys.readouterr().err
    assert main(["convert", "0 0 30 2 *"]) == 1
    assert capsys.readouterr().out == ""


def test_next(capsys):
    assert main(["next", "0 12 * * *", "--from", "2026-11-29T13:00", "-n", "2"]) == 0
    assert capsys.readouterr().out.splitlines() == ["Mon 2026-11-30 12:00", "Tue 2026-12-01 12:00"]


def test_units(capsys):
    assert main(["units", "0 3 * * *", "--name", "backup", "--command", "tar czf /b/a.tgz /data"]) == 0
    out = capsys.readouterr().out
    assert "# backup.service" in out and "# backup.timer" in out and "OnCalendar=*-*-* 03:00:00" in out
    assert main(["units", "0 3 * * *", "--name", "b", "--command", "date +%F"]) == 2


def test_crontab_file(tmp_path, capsys):
    f = tmp_path / "ct"
    f.write_text("CRON_TZ=UTC\n0 1 * * * /bin/true\n0 2 30 2 * /bin/false\n0 3 * * * date +%F\n")
    out_dir = tmp_path / "units"
    assert main(["crontab", str(f), "--outdir", str(out_dir)]) == 1
    out = capsys.readouterr().out
    assert "OnCalendar=*-*-* 01:00:00 UTC" in out
    assert "never runs" in out and "unescaped %" in out and "3 job(s), 2 not converted" in out
    assert sorted(p.name for p in out_dir.iterdir()) == ["cron-2-true.service", "cron-2-true.timer"]


@needs_systemd
def test_verify_matches(capsys):
    assert main(["verify", "30 4 1,15 * 5", "--from", "2026-11-29T10:00", "-n", "6"]) == 0
    assert capsys.readouterr().out.rstrip().endswith("match")


@needs_systemd
@pytest.mark.parametrize(
    "cron",
    [
        "* * * * *", "*/5 * * * *", "*/26 * * * *", "0 */7 * * *", "0 9 * * mon-fri", "30 4 1,15 * 5",
        "0 0 */2 * 1", "0 0 1-31 * 1", "0 0 29 2 *", "15 10 * 1-3 7", "5-59/15 8-18/2 * * *", "0 0 31 * *",
        "0 0 1 1,7 *", "59 23 28-31 * *", "0 6 * * 5-0", "@weekly", "@monthly", "@yearly", "0 0 13 * fri",
        "10,40 */3 * jan,jun,dec *", "0 0 */3 */3 *", "7 7 7 7 7",
    ],
)
def test_systemd_agrees(cron):
    import datetime as dt

    from cron2oncal import parse, to_oncalendar

    s = parse(cron)
    for start in (dt.datetime(2026, 11, 29, 10, 0), dt.datetime(2028, 2, 28, 23, 59), dt.datetime(2027, 12, 31, 0, 0)):
        assert sysd.union_next(to_oncalendar(s), start, 6) == s.next_times(start, 6), (cron, start)
