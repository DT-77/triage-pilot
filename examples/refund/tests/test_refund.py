from payments.refund import net_total, refund


def test_discount():
    assert net_total(5000, 1000) == 4000


def test_big_discount():
    # A voucher can be worth more than the order. Nobody should owe us money after a refund.
    assert net_total(1500, 2000) == 0
    assert refund(1500, 2000, items=1, returned=1) == 0


def test_part_of_an_order():
    assert refund(6000, 0, items=3, returned=1) == 2000
