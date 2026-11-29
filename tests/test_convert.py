import pytest

from cron2oncal import lint, parse, to_oncalendar


def conv(x):
    return to_oncalendar(parse(x))


@pytest.mark.parametrize(
    "cron,expected",
    [
        ("* * * * *", ["*-*-* *:*:00"]),
        ("*/5 * * * *", ["*-*-* *:00/5:00"]),
        ("0 9 * * mon-fri", ["Mon..Fri *-*-* 09:00:00"]),
        ("0 9 * * 1,3,5", ["Mon,Wed,Fri *-*-* 09:00:00"]),
        ("0 0 * * 0", ["Sun *-*-* 00:00:00"]),
        ("0 0 * * 7", ["Sun *-*-* 00:00:00"]),
        ("15 10 * 1-3 *", ["*-01..03-* 10:15:00"]),
        ("0 0 1 1 *", ["*-01-01 00:00:00"]),
        ("@hourly", ["*-*-* *:00:00"]),
        ("0 8,20 * * *", ["*-*-* 08,20:00:00"]),
        ("5,35 * * * *", ["*-*-* *:05,35:00"]),
    ],
)
def test_conversions(cron, expected):
    assert conv(cron) == expected


def test_or_rule_writes_two_lines():
    assert conv("30 4 1,15 * 5") == ["*-*-01,15 04:30:00", "Fri *-*-* 04:30:00"]


def test_and_rule_one_line():
    # */2 starts with *, so the day fields are ANDed, like systemd does inside one line
    assert conv("0 0 */2 * 1") == ["Mon *-*-01,03,05,07,09,11,13,15,17,19,21,23,25,27,29,31 00:00:00"]


def test_full_day_field_collapses_the_or():
    assert conv("0 0 1-31 * 1") == ["*-*-* 00:00:00"]
    assert conv("0 0 1 * 0-6") == ["*-*-* 00:00:00"]


def test_odd_steps_are_written_out():
    # a/d repeats are only used for the plain */d shape; 0/26 skips a run at midnight in systemd 257
    assert conv("*/26 * * * *") == ["*-*-* *:00,26,52:00"]
    assert conv("5-59/15 * * * *") == ["*-*-* *:05/15:00"]


def test_weekdays_never_use_steps():
    assert conv("0 0 * * 3,5,0") == ["Wed,Fri,Sun *-*-* 00:00:00"]
    assert conv("0 0 * * */2") == ["Tue,Thu,Sat,Sun *-*-* 00:00:00"]  # 0,2,4,6 = Sun,Tue,Thu,Sat


def codes(x):
    return [f.code for f in lint(parse(x))]


def test_lint_codes():
    assert codes("0 0 1,15 * mon") == ["C001"]
    assert "C002" in codes("0 0 1-31 * mon")
    assert "C002" in codes("0 0 1 * 0-6")
    assert "C003" in codes("0 0 30 2 *")
    assert "C004" in codes("0 0 31 * *")
    assert "C005" in codes("*/7 * * * *")
    assert "C005" in codes("0 */5 * * *")
    assert "C006" in codes("0 0 * * mon-fri")
    assert codes("0 9 * * 1-5") == []
    assert codes("*/5 * * * *") == []
    assert codes("*/15 * * * *") == []


def test_no_c004_for_a_plain_star():
    assert "C004" not in codes("0 0 * * *")


def test_never_runs_is_error_level():
    f = lint(parse("0 0 31 2 *"))
    assert any(x.level == "error" for x in f)
