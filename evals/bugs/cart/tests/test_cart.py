from shop.cart import total
from shop.prices import with_discount


def test_price():
    assert with_discount(50, 10) == 45


def test_no_discount():
    assert total([(10.0, 2), (1.5, 2)]) == 23.0


def test_discount():
    assert total([(10.0, 2)], 10) == 18.0
