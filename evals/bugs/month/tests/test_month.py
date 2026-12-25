from datetime import date

from dates.month import last_day


def test_february():
    assert last_day(date(2027, 2, 3)) == date(2027, 2, 28)


def test_april():
    assert last_day(date(2027, 4, 30)) == date(2027, 4, 30)


def test_december():
    assert last_day(date(2026, 12, 5)) == date(2026, 12, 31)
