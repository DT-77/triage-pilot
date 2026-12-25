import pytest

from net.retry import delay


@pytest.mark.parametrize("attempt,seconds", [(0, 0.5), (1, 1), (3, 4)])
def test_doubles(attempt, seconds):
    assert delay(attempt) == seconds


@pytest.mark.parametrize("attempt", [6, 10, 50])
def test_never_waits_too_long(attempt):
    assert delay(attempt) == 30
