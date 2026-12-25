from app.version import version


def test_is_text():
    assert isinstance(version(), str)


def test_version():
    assert version() == '1.4.2'
