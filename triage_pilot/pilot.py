"""The steps: see the test fail, ask for a fix, check the fix, and stop there.

It never changes your project. The result is a patch file, and you decide what happens to it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import question
from .rules import Refused, about, judge, make_changes, make_patch, read_answer
from .sandbox import Run, Sandbox

Ask = Callable[[list[dict[str, str]]], str]


class NothingToFix(Exception):
    """The test does not fail here, so there is nothing to work on."""


@dataclass(frozen=True)
class Try:
    cause: str = ""
    change: str = ""   # the patch, or what the model wanted if that was refused
    problem: str = ""  # empty if the fix passed every check
    after: Run = field(default_factory=Run)


@dataclass
class Case:
    project: Path
    test: str
    before: Run
    sources: dict[str, question.Source]
    orders: list[question.Order]
    question: str
    tries: list[Try] = field(default_factory=list)

    @property
    def fix(self) -> Try | None:
        return next((t for t in self.tries if not t.problem), None)


def open_case(project: Path, test: str, sandbox: Sandbox) -> Case:
    """See the test fail first. Without that, a fix could not be checked."""
    before = sandbox.run(project)
    if before.problem:
        raise NothingToFix(f"{before.problem}\n{before.output}")
    results = about(test, before.outcomes)
    if not results:
        known = "\n".join(f"  {name}" for name in before.outcomes) or before.output
        raise NothingToFix(f"There is no test called {test}. What ran:\n{known}")
    if not {"failed", "error"} & set(results.values()):
        raise NothingToFix(f"{test} does not fail here: {', '.join(sorted(set(results.values())))}.")
    sources = question.read_sources(project, test, before.output)
    return Case(project, test, before, sources, question.find_orders(sources),
                question.build(test, before.output, sources))


def solve(case: Case, ask: Ask, sandbox: Sandbox, tries: int = 3) -> None:
    messages = [{"role": "system", "content": question.RULES}, {"role": "user", "content": case.question}]
    for _ in range(tries):
        answer = ask(messages)
        result = check(case, answer, sandbox)
        case.tries.append(result)
        if not result.problem:
            return
        messages += [
            {"role": "assistant", "content": answer},
            {"role": "user", "content": f"That did not work. {result.problem}\n{result.after.output}\n"
                                        "Send a new answer in the same form."},
        ]


def check(case: Case, answer: str, sandbox: Sandbox) -> Try:
    """Rules first, tests second. A change that breaks a rule is never run."""
    try:
        cause, edits = read_answer(answer)
    except Refused as exc:
        return Try(problem=f"Refused. {exc}")
    try:
        new = make_changes(edits, {path: source.text for path, source in case.sources.items()})
    except Refused as exc:
        wanted = "\n".join(f"{e.path}\n{_marked('-', e.find)}\n{_marked('+', e.replace)}" for e in edits)
        return Try(cause, wanted, f"Refused. {exc}")
    data = {path: case.sources[path].encode(text) for path, text in new.items()}
    patch = make_patch({path: case.sources[path].data.decode() for path in data},
                       {path: changed.decode() for path, changed in data.items()})
    after = sandbox.run(case.project, data)
    wrong = [after.problem] if after.problem else judge(case.test, case.before.outcomes, after.outcomes)
    return Try(cause, patch, f"Failed. {' '.join(wrong)}" if wrong else "", after)


def _marked(sign: str, text: str) -> str:
    return "\n".join(sign + line for line in text.splitlines())
