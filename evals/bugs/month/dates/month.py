from datetime import date, timedelta


def last_day(day):
    """The last day of the month."""
    return date(day.year, day.month + 1, 1) - timedelta(days=1)
