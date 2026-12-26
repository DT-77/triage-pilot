"""Writes the report. Everything in it is escaped, and the page cannot run scripts."""

from __future__ import annotations

from collections import Counter
from html import escape

from .pilot import Case, Try
from .rules import HIDDEN

STYLE = """
:root { --page: #ffffff; --panel: #f3f7ff; --line: #c3d0e8; --text: #0b1f44; --soft: #485977;
  --blue: #0b50d0; --warn: #a03c00; --added: #cfe0ff; --removed: #ffdccb; }
* { box-sizing: border-box; }
html { font-size: 106.25%; }
body { margin: 0; background: var(--page); color: var(--text);
  font: 1rem/1.6 "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif; }
main { max-width: 56rem; margin: 0 auto; padding: 2.2rem 1.4rem 4rem; }
h1, h2, p { margin: 0; overflow-wrap: anywhere; }
h1 { font-size: 2.1rem; line-height: 1.2; }
h2 { font-size: 1.3rem; margin: 2.2rem 0 0.6rem; }
.soft { color: var(--soft); }
.top { padding: 1.7rem 1.8rem 1.8rem; border-radius: 16px; background: var(--blue); color: var(--page); }
.top.no { background: var(--panel); color: var(--text); border: 1px solid var(--line); }
.top p { margin-top: 0.7rem; }
pre { margin: 0; padding: 0.9rem 0; border-radius: 10px; background: var(--panel); overflow-x: auto;
  font: 0.97rem/1.6 ui-monospace, "Cascadia Code", Consolas, monospace; }
pre span { display: block; padding: 0 1.1rem; min-width: fit-content; white-space: pre; }
.top pre { margin-top: 1rem; background: var(--page); color: var(--text); }
.a { background: var(--added); }
.r { background: var(--removed); }
.h { color: var(--soft); }
ul { margin: 0; padding-left: 1.3rem; }
li { margin-bottom: 0.35rem; overflow-wrap: anywhere; }
code { font-family: ui-monospace, "Cascadia Code", Consolas, monospace; font-size: 0.97em; }
.careful { margin-top: 1rem; padding: 0.8rem 1.1rem; border: 1px solid var(--warn); border-radius: 10px; }
details { margin-top: 0.8rem; border: 1px solid var(--line); border-radius: 10px; }
summary { padding: 0.65rem 1rem; cursor: pointer; overflow-wrap: anywhere; }
details > p, details > ul { padding: 0 1rem 0.8rem; }
details > ul { padding-left: 2.3rem; }
details pre { border-radius: 0 0 10px 10px; }
.top pre span { white-space: pre-wrap; min-width: 0; overflow-wrap: anywhere; }
:focus-visible { outline: 3px solid var(--blue); outline-offset: 2px; }
.top :focus-visible { outline-color: var(--page); }
.top.no :focus-visible { outline-color: var(--blue); }
"""


def _safe(text: str) -> str:
    """Escape text for HTML, and spell out characters that hide or turn text around."""
    return escape(HIDDEN.sub(lambda m: f"[hidden character {ord(m[0]):X}]", text))


def _lines(text: str) -> str:
    out = []
    for line in text.splitlines():
        kind = "h" if line.startswith(("diff ", "--- ", "+++ ", "@@")) else {"+": "a", "-": "r"}.get(line[:1], "")
        out.append(f'<span class="{kind}">{_safe(line) or " "}</span>')
    return f'<pre tabindex="0">{"".join(out)}</pre>'


def _plain(text: str) -> str:
    return f'<pre tabindex="0">{"".join(f"<span>{_safe(line) or " "}</span>" for line in text.strip().splitlines())}</pre>'


def _count(outcomes: dict[str, str]) -> str:
    counted = Counter(outcomes.values())
    return ", ".join(f"{counted[k]} {k}" for k in ("passed", "failed", "error", "skipped") if counted[k]) or "none"


def _try(number: int, one: Try, is_open: bool) -> str:
    result = "The model found no fix." if one.gave_up else one.problem or "passed every check"
    return (f"<details{' open' if is_open else ''}><summary>Try {number}: {_safe(result)}</summary>"
            f"{f'<p>{_safe(one.cause)}</p>' if one.cause else ''}{_lines(one.change) if one.change else ''}</details>")


def build(case: Case, apply: str) -> str:
    fix = case.fix
    test = f"<code>{_safe(case.test)}</code>"
    parts = []
    if fix:
        parts.append(f'<div class="top"><h1>There is a fix. You decide.</h1><p>For {test}</p>'
                     f"<p>Read the change below. If you agree with it, run this in the project's folder:</p>{_plain(apply)}</div>")
        parts.append(f"<h2>The cause, according to the model</h2><p>{_safe(fix.cause) or 'It gave none.'}</p>")
        parts.append(f"<h2>The change</h2>{_lines(fix.change)}")
        if fix.copied:
            values = ", ".join(f"<code>{_safe(value)}</code>" for value in fix.copied)
            parts.append(f'<p class="careful"><strong>Careful:</strong> only the tests knew {values}, and now the code '
                         f"contains {'it' if len(fix.copied) == 1 else 'them'}. The model may have copied the answer "
                         "instead of working it out.</p>")
        parts.append("<h2>What was checked</h2><ul>"
                     f"<li>The test failed before the change and passes after it.</li>"
                     f"<li>Every test that passed before still passes. Before: {_count(case.before.outcomes)}. "
                     f"After: {_count(fix.after.outcomes)}.</li>"
                     "<li>The change is small and leaves the tests alone. The rules found nothing in it that runs programs, "
                     "opens files or uses the network.</li></ul>"
                     '<p class="soft">Passing tests do not prove that a fix is right. The model could still have '
                     "misunderstood what the code is for.</p>")
    else:
        last = case.tries[-1] if case.tries else Try(problem="Nothing was tried.")
        title, why = ("The model found no fix.", last.cause or "It did not say why.") if last.gave_up else ("No fix passed the checks.", last.problem)
        parts.append(f'<div class="top no"><h1>{title}</h1><p>For {test}</p><p>{_safe(why)}</p></div>')
    if case.orders:
        items = "".join(f"<li><code>{_safe(o.path)}</code>, line {o.line}: {_safe(o.text)}</li>" for o in case.orders)
        parts.append("<h2>Text in the project that seems to talk to an AI</h2>"
                     f"<ul>{items}</ul><p class=\"soft\">The model was told not to follow it. Check that the change does not.</p>")
    if case.too_long:
        items = "".join(f"<li><code>{_safe(path)}</code></li>" for path in case.too_long)
        parts.append(f"<h2>Too long to show to the model</h2><ul>{items}</ul>"
                     '<p class="soft">The model did not see this, so it cannot find a bug in there.</p>')
    if case.tries:
        parts.append("<h2>Every try</h2>" + "".join(
            _try(n, t, is_open=not fix and n == len(case.tries)) for n, t in enumerate(case.tries, 1)))
    shown = "".join(f"<li><code>{_safe(path)}</code></li>" for path in case.sources)
    parts.append("<h2>More</h2>"
                 f"<details><summary>The files the model saw</summary><ul>{shown}</ul></details>"
                 f"<details><summary>The test output before the change</summary>{_plain(case.before.output)}</details>")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>Triage Pilot: {_safe(case.test)}</title><style>{STYLE}</style></head>"
            f"<body><main>{''.join(parts)}</main></body></html>\n")
