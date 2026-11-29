import datetime as dt

import pytest

from cron2oncal.cron import CronError, can_ever_run, parse

D = dt.datetime


def test_basic_fields():
    s = parse("*/15 9-17 * * mon-fri")
    assert s.minutes == {0, 15, 30, 45}
    assert s.hours == set(range(9, 18))
    assert s.dows == {1, 2, 3, 4, 5}
    assert len(s.doms) == 31 and len(s.months) == 12


def test_macros():
    assert parse("@daily").source == "0 0 * * *"
    assert parse("@midnight").source == "0 0 * * *"
    assert parse("@weekly").dows == {0}
    assert parse("@yearly").months == {1}
    assert parse("@HOURLY").minutes == {0}


def test_reboot_is_refused():
    with pytest.raises(CronError, match="@reboot"):
        parse("@reboot")


@pytest.mark.parametrize(
    "bad",
    [
        "* * * *",  # four fields
        "* * * * * *",
        "60 * * * *",
        "* 24 * * *",
        "* * 0 * *",
        "* * 32 * *",
        "* * * 13 *",
        "* * * * 8",
        "*/0 * * * *",
        "5-1 * * * *",
        "5/10 * * * *",  # Vixie cron has no "a/step"
        "1,,2 * * * *",
        "a * * * *",
        "-5 * * * *",
        "٣ * * * *",  # non-ASCII digit
        "* * * foo *",
        "@sometimes",
    ],
)
def test_rejects(bad):
    with pytest.raises(CronError):
        parse(bad)


def test_names_are_case_insensitive_and_seven_is_sunday():
    assert parse("0 0 * JAN-MAR SUN").months == {1, 2, 3}
    assert parse("0 0 * * 7").dows == {0}
    assert parse("0 0 * * 0,7").dows == {0}
    assert parse("0 0 * * 5-0").dows == {5, 6, 0}  # cronie reads 5-0 as 5-7


def test_step_over_a_range():
    assert parse("1-10/3 * * * *").minutes == {1, 4, 7, 10}
    assert parse("0 */7 * * *").hours == {0, 7, 14, 21}


def test_day_rule_or_when_both_restricted():
    s = parse("0 0 1,15 * mon")
    assert s.day_rule_is_or
    assert s.matches(D(2026, 12, 1))  # a Tuesday, the 1st
    assert s.matches(D(2026, 12, 7))  # a Monday, the 7th
    assert not s.matches(D(2026, 12, 8))


def test_day_rule_and_when_one_field_starts_with_star():
    s = parse("0 0 */2 * mon")  # */2 starts with *, so it counts as unrestricted
    assert not s.day_rule_is_or
    assert s.matches(D(2026, 12, 7))  # Monday and odd day
    assert not s.matches(D(2026, 12, 14))  # Monday but even day
    assert not s.matches(D(2026, 12, 3))  # odd day but Thursday


def test_full_range_is_not_a_star():
    s = parse("0 0 1-31 * mon")
    assert s.day_rule_is_or and s.matches(D(2026, 12, 2))  # every day matches


def test_next_times_basic():
    s = parse("30 9 * * mon-fri")
    got = s.next_times(D(2026, 11, 27, 10, 0), 3)  # a Friday after 09:30
    assert got == [D(2026, 11, 30, 9, 30), D(2026, 12, 1, 9, 30), D(2026, 12, 2, 9, 30)]


def test_next_is_strictly_after():
    s = parse("0 12 * * *")
    assert s.next_times(D(2026, 1, 1, 12, 0), 1) == [D(2026, 1, 2, 12, 0)]
    assert s.next_times(D(2026, 1, 1, 11, 59, 30), 1) == [D(2026, 1, 1, 12, 0)]


def test_leap_day_and_never():
    s = parse("0 0 29 2 *")
    assert s.next_times(D(2026, 1, 1), 1) == [D(2028, 2, 29)]
    assert can_ever_run(s)
    n = parse("0 0 30 2 *")
    assert not can_ever_run(n)
    assert n.next_times(D(2026, 1, 1), 1) == []


def test_never_with_and_rule_but_runs_with_or_rule():
    assert not can_ever_run(parse("0 0 31 4 *"))
    assert can_ever_run(parse("0 0 31 4 mon"))  # OR: Mondays in April


def test_whitespace_is_forgiven():
    assert parse("  0   0 *  * * ").source == "0 0 * * *"
