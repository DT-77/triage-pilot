from lists.find import find


def test_middle():
    assert find([1, 3, 5], 3) == 1


def test_missing():
    assert find([1, 3, 5], 4) == -1


def test_last():
    assert find([1, 3, 5, 7], 7) == 3
