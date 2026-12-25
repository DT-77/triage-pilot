from text.snake import snake


def test_simple():
    assert snake('userName') == 'user_name'


def test_one_word():
    assert snake('Name') == 'name'


def test_capitals():
    assert snake('HTTPServer') == 'http_server'
    assert snake('getHTTPCode') == 'get_http_code'
