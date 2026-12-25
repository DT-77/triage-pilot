"""The command line."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import question, report, sandbox
from .model import Model, ModelError
from .pilot import NothingToFix, open_case, solve
from .sandbox import Sandbox, SandboxError


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="triage-pilot",
        description="Finds a small fix for a failing Python test. It never changes your project.")
    p.add_argument("project", nargs="?", type=Path, help="the project's folder")
    p.add_argument("test", nargs="?", help="the failing test, for example tests/test_refund.py::test_big_discount")
    p.add_argument("--setup", action="store_true", help="build the sandbox (needed once)")
    p.add_argument("--question", type=Path, metavar="FILE", help="write the question to a file, to paste into any AI chat")
    p.add_argument("--answer", type=Path, metavar="FILE", help="check an answer from a file instead of asking a model")
    p.add_argument("--out", type=Path, default=Path("triage"), metavar="FOLDER", help="where to put the results (default: triage)")
    p.add_argument("--tries", type=int, default=3, help="how often the model may try (default: 3)")
    p.add_argument("--seconds", type=int, default=60, help="time limit for one run of the tests (default: 60)")
    p.add_argument("--image", default=sandbox.IMAGE, help="another Docker image, if the project needs extra packages")
    p.add_argument("--yes", action="store_true", help="send the code to the model without asking first")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    p = parser()
    args = p.parse_args(argv)
    if args.setup:
        return sandbox.setup()
    if not args.project or not args.test:
        p.error("give a project folder and a test, or use --setup")
    if not args.project.is_dir():
        p.error(f"there is no folder called {args.project}")
    try:
        return run(args)
    except (SandboxError, ModelError, NothingToFix) as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 2


def run(args: argparse.Namespace) -> int:
    box = Sandbox(args.image, args.seconds)
    box.check()
    print("Running the tests in the sandbox.")
    case = open_case(args.project.resolve(), args.test.replace("\\", "/"), box)
    others = sum(result == "passed" for result in case.before.outcomes.values())
    print(f"{case.test} fails. {others} other {'test passes' if others == 1 else 'tests pass'}.")
    for order in case.orders:
        print(f"Careful: {order.path}, line {order.line} seems to talk to an AI: {order.text}")
    for path in case.too_long:
        print(f"Careful: {path} is too long to show to the model, so it cannot find a bug in there.")

    if args.question:
        args.question.write_text(f"{question.RULES}\n{case.question}", encoding="utf-8")
        print(f"\nThe question is in {args.question}. Paste it into any AI chat, save the answer in a file, "
              "and run this again with --answer FILE.")
        return 0

    if args.answer:
        answer = args.answer.read_text(encoding="utf-8")
        solve(case, lambda _: answer, box, tries=1)
    else:
        model = Model.from_env()
        if not model.is_local and not args.yes and not _allowed(case.sources, model.host):
            print("Nothing was sent.")
            return 1
        print(f"Asking {model.name}. This can take a few minutes.")
        solve(case, model.ask, box, tries=max(1, args.tries))

    for number, one in enumerate(case.tries, 1):
        print(f"Try {number}: {one.problem or 'passed every check.'}")
    args.out.mkdir(parents=True, exist_ok=True)
    patch, page = args.out / "fix.patch", args.out / "report.html"
    patch.unlink(missing_ok=True)
    apply = _apply_command(args.project.resolve(), patch.resolve())
    page.write_text(report.build(case, apply), encoding="utf-8")
    if not case.fix:
        print(f"\nNo fix. The report is {page}")
        return 1
    patch.write_text(case.fix.change, encoding="utf-8", newline="")
    if case.fix.copied:
        print(f"Careful: only the tests knew {', '.join(case.fix.copied)}, and now the code contains "
              f"{'it' if len(case.fix.copied) == 1 else 'them'}. The model may have copied the answer instead of working it out.")
    print(f"\nThere is a fix. Nothing in your project has changed.\nRead {page} first. If you agree, run this in the "
          f"project's folder:\n  {apply}")
    return 0


def _apply_command(project: Path, patch: Path) -> str:
    try:
        way = Path(os.path.relpath(patch, project)).as_posix()
    except ValueError:  # another drive on Windows
        way = patch.as_posix()
    # Git reads the paths in a patch from the top of the repository. If the project is a folder
    # further down, git has to be told, or it skips the patch without a word.
    top = next((folder for folder in (project, *project.parents) if (folder / ".git").exists()), project)
    inside = "" if top == project else f'--directory="{project.relative_to(top).as_posix()}" '
    return f'git apply {inside}"{way}"'


def _allowed(sources: dict[str, question.Source], host: str) -> bool:
    print(f"\nThis sends these files and the test output to {host}:")
    for path in sources:
        print(f"  {path}")
    try:
        return input("Send them? [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False
