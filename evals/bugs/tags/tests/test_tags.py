from notes.tags import add_tag


def test_with_a_list():
    assert add_tag('b', ['a']) == ['a', 'b']


def test_two_new_lists():
    assert add_tag('x') == ['x']
    assert add_tag('y') == ['y']
