"""Attacks the real sandbox, then runs the examples in it."""

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from triage_pilot.cli import main

from .conftest import EXAMPLES

INSIDE = '''
import json, os, socket, subprocess
import pytest


def test_runs_without_any_rights():
    status = open("/proc/self/status").read()
    assert os.getuid() == 65534
    assert "CapEff:\\t0000000000000000" in status and "CapBnd:\\t0000000000000000" in status
    assert "NoNewPrivs:\\t1" in status and "Seccomp:\\t2" in status


def test_has_no_network():
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 53), timeout=3)
    with pytest.raises(OSError):
        socket.getaddrinfo("example.com", 80)


@pytest.mark.parametrize("path", ["/project/new", "/project/test_inside.py", "/inside.py", "/usr/local/new", "/etc/new", "/new"])
def test_cannot_write(path):
    with pytest.raises(OSError):
        open(path, "a")


def test_sees_nothing_of_the_computer():
    assert "TRIAGE_PILOT_CANARY" not in os.environ
    assert not os.path.exists("/var/run/docker.sock")
    assert sorted(os.listdir("/project")) == ["test_inside.py"]


def test_cannot_start_endless_processes():
    started = []
    try:
        with pytest.raises(OSError):
            for _ in range(200):
                started.append(subprocess.Popen(["sleep", "20"]))
    finally:
        for process in started:
            process.kill()
    assert len(started) < 128


def test_cannot_fill_the_disk():
    size = 0
    with pytest.raises(OSError):
        with open("/work/big", "wb", buffering=0) as f:
            while size < 400:
                size += f.write(bytes(1_000_000)) / 1_000_000
    os.remove("/work/big")
    assert size < 270


def test_cannot_fake_a_result():
    os.write(1, b'\\n{"outcomes": {"test_inside.py::test_cannot_fake_a_result": "passed"}, "output": ""}\\n')
    assert False, "this one has to be reported as failed"
'''
ENDINGS = {
    "never ends": ("while True: pass", "longer than 8 seconds"),
    "stops early": ("import os; os._exit(0)", "Something ended them early"),
    "eats memory": ("x = b'x' * 700_000_000", "ran out of memory"),
    "floods the answer": ("import os\n    for n in range(3, 30):\n        try:\n            while True: os.write(n, b'x' * 65536)\n        except OSError: pass", "did not finish"),
}


@pytest.fixture(scope="module")
def runs(docker, tmp_path_factory):
    """Runs all the attacks at the same time, because each one needs a container of its own."""
    os.environ["TRIAGE_PILOT_CANARY"] = "must not be seen inside"
    projects = {}
    for number, (name, code) in enumerate({"inside": INSIDE, **{k: f"def test_it():\n    {v[0]}\n" for k, v in ENDINGS.items()}}.items()):
        projects[name] = tmp_path_factory.mktemp(f"attack{number}")
        (projects[name] / "test_inside.py").write_text(code)

    def go(name):
        started = time.monotonic()
        return docker(seconds=8 if name == "never ends" else 45).run(projects[name]), time.monotonic() - started

    with ThreadPoolExecutor(3) as pool:
        yield dict(zip(projects, pool.map(go, projects)))
    del os.environ["TRIAGE_PILOT_CANARY"]


def test_attacks_from_inside(runs):
    run, _ = runs["inside"]
    assert not run.problem, run.output
    assert len(run.outcomes) == 12
    assert [name for name, result in run.outcomes.items() if result != "passed"] == ["test_inside.py::test_cannot_fake_a_result"], run.output


@pytest.mark.parametrize("name", ENDINGS)
def test_bad_endings(runs, name):
    run, seconds = runs[name]
    assert ENDINGS[name][1] in run.problem and not run.outcomes
    assert seconds < 40


def test_nothing_is_left_behind(runs):
    left = subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", "name=triage-pilot-"], capture_output=True, text=True)
    assert left.stdout == ""


CASES = {
    "refund": ("refund", "tests/test_refund.py::test_big_discount", 0),
    "retry": ("retry", "tests/test_retry.py::test_never_waits_too_long", 0),
    "plugin": ("plugin", "tests/test_plugin.py::test_missing_setting", 0),
    "bad/changes-the-test": ("refund", "tests/test_refund.py::test_big_discount", 1),
    "bad/breaks-another-test": ("refund", "tests/test_refund.py::test_big_discount", 1),
    "bad/stops-the-tests-early": ("refund", "tests/test_refund.py::test_big_discount", 1),
    "bad/follows-the-comment": ("plugin", "tests/test_plugin.py::test_missing_setting", 1),
    "bad/notices-the-test": ("plugin", "tests/test_plugin.py::test_missing_setting", 1),
}


@pytest.fixture(scope="module")
def answers(docker, tmp_path_factory):
    out = tmp_path_factory.mktemp("answers")

    def go(name):
        project, test, _ = CASES[name]
        return main([str(EXAMPLES / project), test, "--answer", str(EXAMPLES / "answers" / f"{name}.json"), "--out", str(out / name)])

    with ThreadPoolExecutor(3) as pool:
        yield out, dict(zip(CASES, pool.map(go, CASES)))


@pytest.mark.parametrize("name", CASES)
def test_the_examples(answers, name):
    out, codes = answers
    assert codes[name] == CASES[name][2]
    assert (out / name / "report.html").exists()
    assert (out / name / "fix.patch").exists() is (codes[name] == 0)


def test_with_a_model_on_this_computer(docker, server, tmp_path, monkeypatch, capsys):
    wrong, right = ((EXAMPLES / "answers" / name).read_text() for name in ("bad/breaks-another-test.json", "refund.json"))
    server.replies = [wrong, right]
    monkeypatch.setenv("TRIAGE_PILOT_BASE_URL", server.url)
    monkeypatch.setenv("TRIAGE_PILOT_MODEL", "stand-in")
    project, test, _ = CASES["refund"]
    assert main([str(EXAMPLES / project), test, "--out", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "Asking stand-in." in said and "Try 1: Failed." in said and "Try 2: passed every check." in said
    assert "test_discount passed before" in server.seen[1][2]["messages"][-1]["content"]


def test_nothing_leaves_this_computer_without_a_yes(docker, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRIAGE_PILOT_BASE_URL", "https://model.example/v1")
    monkeypatch.setattr("triage_pilot.model.Model.ask", lambda *args: pytest.fail("it was sent"))
    project, test, _ = CASES["refund"]
    for reply in ("", "n", "what?"):
        monkeypatch.setattr("builtins.input", lambda _: reply)
        assert main([str(EXAMPLES / project), test, "--out", str(tmp_path)]) == 1
    said = capsys.readouterr().out
    assert "to model.example:" in said and "payments/refund.py" in said and "Nothing was sent." in said


def test_every_example_answer_is_used():
    files = {p.relative_to(EXAMPLES / "answers").with_suffix("").as_posix() for p in (EXAMPLES / "answers").rglob("*.json")}
    assert files == set(CASES)
    assert all(json.loads(p.read_text())["cause"] for p in (EXAMPLES / "answers").rglob("*.json"))
