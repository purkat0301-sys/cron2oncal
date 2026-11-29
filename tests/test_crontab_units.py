import pytest

from cron2oncal.crontab import parse_crontab
from cron2oncal.units import CommandError, exec_start, service_unit, slug, split_percent, timer_unit

SAMPLE = """\
# comment
MAILTO=me@example.com
CRON_TZ="Asia/Shanghai"

30 2 * * mon /usr/local/bin/backup.sh --full
@daily echo hi
0 0 * * bogus nope
5 5 * *
"""


def test_parse_crontab():
    jobs = parse_crontab(SAMPLE)
    assert [j.line for j in jobs] == [5, 6, 7, 8]
    assert jobs[0].command == "/usr/local/bin/backup.sh --full"
    assert jobs[0].env == {"MAILTO": "me@example.com", "CRON_TZ": "Asia/Shanghai"}
    assert jobs[1].schedule_text == "@daily" and jobs[1].command == "echo hi"
    assert jobs[2].error and "bogus" in jobs[2].error
    assert jobs[3].error


def test_system_crontab_has_a_user():
    jobs = parse_crontab("17 * * * * root cd / && run-parts /etc/cron.hourly\n", system=True)
    assert jobs[0].user == "root" and jobs[0].command == "cd / && run-parts /etc/cron.hourly"


def test_percent():
    assert split_percent(r"date +\%F") == "date +%F"
    with pytest.raises(CommandError):
        split_percent("date +%F")
    with pytest.raises(CommandError):
        split_percent("mail -s hi me%body")


def test_exec_start_quoting():
    assert exec_start("echo hi") == '/bin/sh -c "echo hi"'
    assert exec_start('echo "a b"') == '/bin/sh -c "echo \\"a b\\""'
    assert exec_start("echo $HOME") == '/bin/sh -c "echo $$HOME"'
    assert exec_start(r"date +\%F") == '/bin/sh -c "date +%%F"'
    assert exec_start("echo a\\b") == '/bin/sh -c "echo a\\\\b"'


def test_slug():
    assert slug("/usr/local/bin/backup.sh --full") == "backup.sh"
    assert slug("") == "job"
    assert slug("  ") == "job"


def test_units_text():
    s = service_unit("x", "echo hi", user="bob", env={"PATH": "/bin", "MAILTO": "a@b"})
    assert "User=bob" in s and 'Environment="PATH=/bin"' in s and "MAILTO" not in s
    assert "Type=oneshot" in s
    t = timer_unit("x", ["Mon *-*-* 02:30:00", "*-*-01 02:30:00"], persistent=True, tz="Asia/Shanghai")
    assert t.count("OnCalendar=") == 2 and "OnCalendar=Mon *-*-* 02:30:00 Asia/Shanghai" in t
    assert "Persistent=true" in t and "AccuracySec=1s" in t and "WantedBy=timers.target" in t
    assert "Persistent" not in timer_unit("x", ["*-*-* 00:00:00"])
