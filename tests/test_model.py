import json
import socket

import pytest

from triage_pilot.model import Model, ModelError, Unfinished


def test_a_question_and_an_answer(server):
    assert Model(server.url, "some-model", "test-value").ask([{"role": "user", "content": "hi"}]) == "hello"
    path, key, body = server.seen[0]
    assert (path, key, body["model"], body["messages"][0]["content"]) == ("/v1/chat/completions", "Bearer test-value", "some-model", "hi")
    assert "temperature" not in body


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


def answer(text="a guess", finish="stop", tokens=0):
    return json.dumps({"choices": [{"message": {"content": text}, "finish_reason": finish}], "usage": {"prompt_tokens": tokens}})


def test_a_question_that_was_cut_gets_no_answer(server):
    """Ollama kept 2,050 tokens of a question like this one, without the rules, and said nothing about it."""
    question = [{"role": "user", "content": "    return value * 3  # convert to the base unit\n" * 900}]
    server.raw = (200, {}, answer(tokens=2050))
    with pytest.raises(ModelError, match="more"):
        Model(server.url).ask(question)
    server.raw = (200, {}, answer(tokens=11_700))
    assert Model(server.url).ask(question) == "a guess"


def test_a_model_without_enough_room(server):
    server.raw = (400, {}, '{"error": "the prompt is longer than the context length currently available to the model"}')
    with pytest.raises(ModelError, match="too little room"):
        Model(server.url).ask([])


def test_an_answer_that_never_ends(server):
    server.raw = (200, {}, answer('{"cause": "the', finish="length"))
    with pytest.raises(Unfinished, match="ran out of room"):
        Model(server.url).ask([])
    with socket.create_server(("127.0.0.1", 0)) as silent, pytest.raises(Unfinished, match="0.2 seconds"):
        Model(f"http://127.0.0.1:{silent.getsockname()[1]}/v1", seconds=0.2).ask([])


def test_a_wide_table_is_not_a_cut_question(server):
    server.raw = (200, {}, answer("fine", tokens=60))
    assert Model(server.url).ask([{"role": "user", "content": "name" + " " * 9000 + "price"}]) == "fine"


@pytest.mark.parametrize("url", ["http://example.com/v1", "ftp://127.0.0.1/", "http://127.0.0.1.example.com/v1", ""])
def test_nothing_is_sent_without_encryption(url):
    with pytest.raises(ModelError, match="https"):
        Model(url, key="test-value").ask([])


def test_the_key_does_not_show_up_in_messages():
    assert "test-value" not in repr(Model(key="test-value"))
