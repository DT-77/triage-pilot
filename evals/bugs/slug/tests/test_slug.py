from text.slug import slugify


def test_simple():
    assert slugify('Hello World') == 'hello-world'


def test_numbers():
    assert slugify('Top 10') == 'top-10'


def test_punctuation():
    assert slugify('Hello, World!') == 'hello-world'
