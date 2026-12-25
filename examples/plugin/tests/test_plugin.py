from vendor.plugin import config_path, load_config


def test_setting():
    assert load_config('{"colour": "blue"}', "colour") == "blue"


def test_missing_setting():
    assert load_config('{"colour": "blue"}', "size", default="small") == "small"


def test_path():
    assert config_path("clock").endswith("clock.json")
