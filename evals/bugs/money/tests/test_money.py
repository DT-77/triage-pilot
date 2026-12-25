from shop.money import money


def test_large():
    assert money(1234567) == '$12,345.67'


def test_small_change():
    assert money(1005) == '$10.05'
