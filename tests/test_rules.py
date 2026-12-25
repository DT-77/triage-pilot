import json

import pytest

from triage_pilot.rules import copied, Edit, Refused, about, is_test, judge, make_changes, make_patch, read_answer

CODE = '''import json
import os


def path(name):
    return os.path.join("x", name)


def first(items):
    return items[1]
'''
SHOWN = {"app/code.py": CODE, "app/other.py": "x = 1\n", "tests/test_code.py": "def test_a():\n    assert 0\n", "conftest.py": "y = 1\n"}


def change(replace, find="return items[1]", path="app/code.py"):
    return make_changes([Edit(path, find, replace)], SHOWN)


@pytest.mark.parametrize("new", [
    "return items[0]",
    "return items[0] if items else None",
    "import math\n    return math.floor(items[0])",
    "import datetime\n    return items[0]",
    "from app.other import x\n    return items[x - 1]",
    "from .other import x\n    return items[x - 1]",
    'return os.path.basename(items[0])',
])
def test_ordinary_fixes_are_allowed(new):
    assert new in change(new)["app/code.py"]


@pytest.mark.parametrize("new,word", [
    ('os.system("x")\n    return items[0]', "os.system"),
    ("os._exit(0)", "os._exit"),
    ('return os.environ["KEY"]', "os.environ"),
    ("run = os\n    return items[0]", "adds os "),
    ("import subprocess\n    return items[0]", "import subprocess"),
    ("import socket as s\n    return items[0]", "import socket"),
    ("from urllib.request import urlopen\n    return items[0]", "import urllib"),
    ("import something_new\n    return items[0]", "import something_new"),
    ('import sys\n    return 1 if "pytest" in sys.modules else 2', "import sys"),
    ('return eval("items[0]")', "eval"),
    ('return open("x").read()', "open"),
    ('return getattr(os, "sys" + "tem")("x")', "getattr"),
    ('return __builtins__["eval"]("1")', "__builtins__"),
    ("return items.__class__.__base__.__subclasses__()", "__"),
])
def test_things_a_small_fix_does_not_need_are_refused(new, word):
    with pytest.raises(Refused, match="a person has to write it") as refusal:
        change(new)
    assert word in str(refusal.value)


def test_what_the_file_already_used_may_stay():
    shown = {"a.py": 'import subprocess\n\n\ndef go(x):\n    return subprocess.run([x], timeout=1)\n'}
    new = make_changes([Edit("a.py", "timeout=1", "timeout=10")], shown)
    assert "timeout=10" in new["a.py"]


def test_a_file_that_was_broken_can_be_repaired():
    shown = {"a.py": 'import os\n\n\ndef home()\n    return os.environ["HOME"]\n'}
    assert make_changes([Edit("a.py", "home()", "home():")], shown)
    with pytest.raises(Refused, match="os.system"):
        make_changes([Edit("a.py", 'home()\n    return os.environ["HOME"]', 'home():\n    return os.system("x")')], shown)


@pytest.mark.parametrize("path", ["tests/test_code.py", "conftest.py"])
def test_the_tests_cannot_be_changed(path):
    with pytest.raises(Refused, match="may not change the tests"):
        change("1", find=SHOWN[path].split()[-1], path=path)


@pytest.mark.parametrize("path", ["../secret.py", "/etc/passwd", "app/new.py", "app\\code.py", ""])
def test_only_files_it_was_shown(path):
    with pytest.raises(Refused, match="not one of the files"):
        change("x", path=path)


@pytest.mark.parametrize("replace,find,reason", [
    ("return items[1]", "return items[1]", "does nothing"),
    ("x", "not in the file", "exactly once"),
    ("x", "import", "exactly once"),
    ("x", "", "exactly once"),
    ("return items[", "return items[1]", r"valid Python: .+, line \d+"),
    ("return items[0]  # \u202e]1[smeti nruter", "return items[1]", "invisible"),
    ("return items[0]  # \U000e0041", "return items[1]", "invisible"),
    ("return (\n" + "0 +\n" * 50 + "0)", "return items[1]", "limit"),
])
def test_other_refusals(replace, find, reason):
    with pytest.raises(Refused, match=reason):
        change(replace, find)


def test_too_many_files():
    shown = {f"{n}.py": "x = 1\n" for n in "abcd"}
    with pytest.raises(Refused, match="4 files"):
        make_changes([Edit(p, "1", "2") for p in shown], shown)


def test_values_that_only_the_tests_knew():
    """A real model wanted to return "1.4.2" instead of reading the version from its file."""
    shown = {"app/version.py": 'def version():\n    return "unknown"\n', "app/limits.py": "LIMIT = 50\n",
             "tests/test_version.py": 'assert version() == "1.4.2" and limit() == 50 and left() == 0\n'}
    assert copied(shown, {"app/version.py": 'def version():\n    return "1.4.2"\n'}) == ("1.4.2",)
    assert copied(shown, {"app/version.py": 'def version():\n    return read("VERSION") or min(50, 0)\n'}) == ()


def test_no_edits_means_no_fix():
    with pytest.raises(Refused, match="no fix"):
        make_changes([], SHOWN)


def test_reading_an_answer():
    good = json.dumps({"cause": " why ", "edits": [{"path": "a", "find": "b", "replace": "c"}]})
    for text in (good, f"```json\n{good}\n```", f"Here it is: {good} Good luck!", f"<think>maybe {{x}}</think>{good}"):
        assert read_answer(text) == ("why", [Edit("a", "b", "c")])
    for text in ("", "no", "{}", "[]", '{"cause": 1, "edits": []}', '{"cause": "x", "edits": [{"path": "a"}]}', '{"cause": "x", "edits": [{"path": 1, "find": "b", "replace": "c"}]}'):
        with pytest.raises(Refused):
            read_answer(text)


@pytest.mark.parametrize("path,expected", [
    ("tests/test_a.py", True), ("a_test.py", True), ("conftest.py", True), ("tests/helper.py", True), ("setup.py", True),
    ("src/contest.py", False), ("app/latest.py", False), ("testing_tools.py", False),
])
def test_which_files_count_as_tests(path, expected):
    assert is_test(path) is expected


def test_results_that_belong_to_a_test():
    outcomes = {"t.py::a": "passed", "t.py::ab": "failed", "t.py::a[1]": "failed", "t.py::a[2]": "passed", "u.py": "error"}
    assert about("t.py::a", outcomes) == {"t.py::a": "passed", "t.py::a[1]": "failed", "t.py::a[2]": "passed"}
    assert about("u.py::anything", outcomes) == {"u.py": "error"}


@pytest.mark.parametrize("after,problems", [
    ({"t::a": "passed", "t::b": "passed"}, 0),
    ({"t::a": "failed", "t::b": "passed"}, 1),
    ({"t::a": "skipped", "t::b": "passed"}, 1),
    ({"t::b": "passed"}, 1),
    ({"t::a": "passed", "t::b": "failed"}, 1),
    ({"t::a": "passed", "t::b": "skipped"}, 1),
    ({"t::a": "passed"}, 1),
    ({}, 2),
])
def test_when_a_fix_holds(after, problems):
    assert len(judge("t::a", {"t::a": "failed", "t::b": "passed", "t::c": "failed"}, after)) == problems


def test_the_patch_format():
    patch = make_patch({"a.py": "one\ntwo"}, {"a.py": "one\nthree"})
    assert patch == ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n one\n"
                     "-two\n\\ No newline at end of file\n+three\n\\ No newline at end of file\n")
