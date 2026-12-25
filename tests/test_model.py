import pytest

from triage_pilot.model import Model, ModelError


def test_a_question_and_an_answer(server):
    assert Model(server.url, "some-model", "test-value").ask([{"role": "user", "content": "hi"}]) == "hello"
    path, key, body = server.seen[0]
    assert (path, key, body["model"], body["messages"][0]["content"]) == ("/v1/chat/completions", "Bearer test-value", "some-model", "hi")


def test_no_key_no_header(server):
    Model(server.url).ask([])
    assert server.seen[0][1] is None


def test_a_redirect_does_not_get_your_key(server):
    server.raw = (302, {"Location": server.url + "/elsewhere"}, "")
    with pytest.raises(ModelError, match="302"):
        Model(server.url, key="test-value").ask([])
    assert len(server.seen) == 1


@pytest.mark.parametrize("answer", ["", "not json", "[]", "{}", '{"choices": []}'])
def test_strange_answers(server, answer):
    server.raw = (200, {}, answer)
    with pytest.raises(ModelError):
        Model(server.url).ask([])


@pytest.mark.parametrize("url", ["http://example.com/v1", "ftp://127.0.0.1/", "http://127.0.0.1.example.com/v1", ""])
def test_nothing_is_sent_without_encryption(url):
    with pytest.raises(ModelError, match="https"):
        Model(url, key="test-value").ask([])


def test_the_key_does_not_show_up_in_messages():
    assert "test-value" not in repr(Model(key="test-value"))
