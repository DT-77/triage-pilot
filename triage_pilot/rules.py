"""Decides whether a fix is allowed. The model has no say in this.

A model can be wrong, take a shortcut, or be talked into something by text in the project.
So its answer is only a request. These rules look at the change before it is ever run, and
judge() looks at the test results afterwards.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath

MAX_FILES = 3
MAX_CHANGED_LINES = 40

# What a small fix may start to use. Anything else that is new has to be written by a person.
SAFE_IMPORTS = {
    "__future__", "abc", "bisect", "calendar", "cmath", "collections", "copy", "datetime", "decimal", "enum",
    "fractions", "functools", "heapq", "itertools", "json", "math", "numbers", "operator", "re", "statistics",
    "string", "textwrap", "time", "types", "typing", "unicodedata", "zoneinfo", "dataclasses",
}
RISKY_NAMES = {
    # built-in functions that run text as code, open files or reach around other rules
    "__builtins__", "__import__", "__loader__", "breakpoint", "compile", "delattr", "eval", "exec", "getattr",
    "globals", "input", "locals", "open", "setattr", "vars",
    # modules that may already be imported
    "asyncio", "atexit", "builtins", "code", "ctypes", "ftplib", "gc", "http", "httpx", "importlib", "inspect",
    "marshal", "multiprocessing", "os", "pathlib", "pickle", "pty", "pytest", "requests", "runpy", "shelve",
    "shutil", "signal", "site", "smtplib", "socket", "subprocess", "sys", "tempfile", "threading", "unittest",
    "urllib", "webbrowser",
}
HARMLESS = {"os.path", "os.sep", "os.linesep", "os.fspath", "sys.maxsize"}

# Characters that are invisible or turn text around, so code can look different from what it does.
HIDDEN = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f"
                    "\u3164\ufe00-\ufe0f\ufeff\uffa0\U000e0000-\U000e0fff]")


class Refused(Exception):
    """The answer breaks a rule. The message is shown to you and to the model."""


@dataclass(frozen=True)
class Edit:
    path: str
    find: str
    replace: str


def read_answer(text: str) -> tuple[str, list[Edit]]:
    """Read the model's JSON, even if it is wrapped in a code block or in other text."""
    text = re.sub(r"(?s)<think>.*?</think>", "", text)
    start, end = text.find("{"), text.rfind("}")
    try:
        answer = json.loads(text[start:end + 1])
        cause = answer["cause"]
        edits = [Edit(e["path"], e["find"], e["replace"]) for e in answer["edits"]]
        if not isinstance(cause, str) or not all(isinstance(v, str) for e in edits for v in (e.path, e.find, e.replace)):
            raise TypeError
    except (KeyError, TypeError, ValueError):
        raise Refused("The answer is not in the form that was asked for.") from None
    return cause.strip(), edits


def is_test(path: str) -> bool:
    parts = PurePosixPath(path.lower())
    return (parts.name.startswith("test_") or parts.name.endswith("_test.py")
            or parts.name in {"conftest.py", "setup.py", "noxfile.py"}
            or bool({"test", "tests", "testing"} & set(parts.parts[:-1])))


def make_changes(edits: list[Edit], shown: dict[str, str]) -> dict[str, str]:
    """Apply the edits to the files the model was shown, or refuse them all."""
    if not edits:
        raise Refused("The model has no fix.")
    changed: dict[str, str] = {}
    for edit in edits:
        if edit.path not in shown:
            raise Refused(f"It wants to change {edit.path}, which is not one of the files it was shown.")
        if is_test(edit.path):
            raise Refused(f"It wants to change {edit.path}. A fix may not change the tests.")
        text = changed.get(edit.path, shown[edit.path])
        if not edit.find or text.count(edit.find) != 1:
            raise Refused(f"The text to replace must appear exactly once in {edit.path}, "
                          f"but it appears {text.count(edit.find) if edit.find else 0} times.")
        changed[edit.path] = text.replace(edit.find, edit.replace)
    changed = {path: text for path, text in changed.items() if text != shown[path]}
    if not changed:
        raise Refused("The change does nothing.")
    if len(changed) > MAX_FILES:
        raise Refused(f"It changes {len(changed)} files. The limit is {MAX_FILES}.")
    lines = sum(line[0] in "+-" for path in changed for line in _diff(path, shown[path], changed[path])[2:])
    if lines > MAX_CHANGED_LINES:
        raise Refused(f"It changes {lines} lines. The limit is {MAX_CHANGED_LINES}.")
    projects_own = {PurePosixPath(p).parts[0].removesuffix(".py") for p in shown}
    for path, text in changed.items():
        _check_code(path, shown[path], text, projects_own)
    return changed


def _check_code(path: str, old: str, new: str, projects_own: set[str]) -> None:
    if len(HIDDEN.findall(new)) > len(HIDDEN.findall(old)):
        raise Refused(f"It adds invisible characters to {path}.")
    try:
        after = _uses(ast.parse(new))
    except SyntaxError as exc:
        raise Refused(f"{path} would no longer be valid Python: {exc.msg}, line {exc.lineno}.") from None
    except (ValueError, RecursionError, MemoryError):
        raise Refused(f"{path} would no longer be valid Python.") from None
    try:
        before = _uses(ast.parse(old))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        # Perhaps the broken file is the bug. Then what was there can only be searched as text.
        before = Counter({thing: old.count(thing.removeprefix("import ")) for thing in after})
    for thing in sorted(after - before):
        module = thing.removeprefix("import ")
        if thing in HARMLESS or (module != thing and module in SAFE_IMPORTS | projects_own):
            continue
        raise Refused(f"It adds {thing} to {path}. A small fix should not need that, so a person has to write it.")


def _uses(tree: ast.AST) -> Counter[str]:
    """Count the things in some code that could do harm."""
    found: Counter[str] = Counter()
    inner: set[int] = set()
    for node in ast.walk(tree):  # goes from the outside in, so os.path comes before os
        if isinstance(node, ast.Import):
            found.update(f"import {alias.name.split('.')[0]}" for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if not node.level:
                found[f"import {(node.module or '').split('.')[0]}"] += 1
        elif isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in RISKY_NAMES:
                found[f"{node.value.id}.{node.attr}"] += 1
                inner.add(id(node.value))
            if node.attr.startswith("__"):
                found[node.attr] += 1
        elif isinstance(node, ast.Name) and node.id in RISKY_NAMES and id(node) not in inner:
            found[node.id] += 1
    return found


def copied(shown: dict[str, str], changed: dict[str, str]) -> tuple[str, ...]:
    """Values in the change that only the tests knew.

    A model can write the expected answer into the code instead of working it out. Every test
    passes then, so a person has to judge it.
    """
    expected = {value for path, text in shown.items() if is_test(path) for value in _values(text)}
    known = "\n".join(text for path, text in shown.items() if not is_test(path))
    return tuple(sorted(v for v in expected if v not in known and any(v in _values(text) for text in changed.values())))


def _values(code: str) -> set[str]:
    """The numbers and texts in some code. Single characters are left out, because they are everywhere."""
    try:
        nodes = ast.walk(ast.parse(code.removeprefix("\ufeff")))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    return {str(n.value) for n in nodes
            if isinstance(n, ast.Constant) and type(n.value) in (str, int, float) and len(str(n.value)) > 1}


def _diff(path: str, old: str, new: str) -> list[str]:
    split = re.compile(r"(?<=\n)")  # only real line ends, the way git counts lines
    return list(difflib.unified_diff([x for x in split.split(old) if x], [x for x in split.split(new) if x],
                                     f"a/{path}", f"b/{path}"))


def make_patch(old: dict[str, str], new: dict[str, str]) -> str:
    """Write the change in the form that "git apply" reads."""
    out = []
    for path in sorted(new):
        out.append(f"diff --git a/{path} b/{path}\n")
        for line in _diff(path, old[path], new[path]):
            out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(out)


def about(test: str, outcomes: dict[str, str]) -> dict[str, str]:
    """The results that belong to one test, including its variations and a file that did not load."""
    return {name: result for name, result in outcomes.items()
            if name == test or name.startswith((test + "[", test + "::"))
            or (result == "error" and name == test.split("::")[0])}


def judge(test: str, before: dict[str, str], after: dict[str, str]) -> list[str]:
    """What is still wrong after the change. An empty list means the fix holds."""
    results = about(test, after)
    wrong = [f"{name}: {result}" for name, result in results.items() if result != "passed"]
    if not results:
        wrong.append(f"{test} did not run any more.")
    for name, was in before.items():
        now = after.get(name, "gone")
        if was == "passed" and now != "passed" and name not in results:
            wrong.append(f"{name} passed before, and now it is: {now}.")
    return wrong
