import math

import pytest

from shapes.area import circle_area


def test_one():
    assert circle_area(1) == pytest.approx(math.pi)


def test_three():
    assert circle_area(3) == pytest.approx(9 * math.pi)


def test_two():
    assert circle_area(2) == pytest.approx(2 * math.pi)
