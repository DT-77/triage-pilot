from dates.leap import is_leap


def test_ordinary():
    assert is_leap(2024) and not is_leap(2023)


def test_2000():
    assert is_leap(2000)


def test_century():
    assert not is_leap(1900)
