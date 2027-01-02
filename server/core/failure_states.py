"""The 'Failure states:' line of a checklist item (principle P-4: every failure state has a response).

Pure functions over text; standard library only; no I/O, no timers. The line follows the response-map format of
agent-manager-pipeline-ops (docs/failure-response-map.md: state | emitter | responder | deadline). The item is the
emitter, so the line gives the other three columns, one entry per failure state, separated by semicolons:

    Failure states: <state> -> <responder> by <deadline>; <state> -> <responder> by <deadline>
    Failure states: none (<reason>)

A log line alone is not a responder (P-4): the responder is what notices the failure and what it does next.
The whole line is one body line, so the page shows it as one wrapped line at 375 px.
"""
from __future__ import annotations

import re

LINE_RE = re.compile(r"^\s*failure states:\s*(.*?)\s*$", re.I)
NONE_RE = re.compile(r"^none\s*\(\s*(\S.*?)\s*\)", re.I)
ENTRY_RE = re.compile(r"^(?P<state>.+?)\s*->\s*(?P<responder>.+?)\s+by\s+(?P<deadline>\S.*)$", re.I)

FORMAT = ("Failure states: <state> -> caught by <event>, goes to <role> by <deadline>; <next state> -> ... "
          "or Failure states: none (<reason>)")


def _lines(body) -> list[str]:
    if isinstance(body, str):
        return body.split("\n")
    return [str(x) for x in (body or [])]


def parse(body) -> dict:
    """Read the Failure states line of an item body (a string or a list of lines).

    Returns {'present': bool, 'none': bool, 'reason': str, 'states': [{'state','responder','deadline'}], 'problems': [str]}.
    'problems' is empty exactly when the line is present and follows the format. The first such line is the one read.
    """
    out = {"present": False, "none": False, "reason": "", "states": [], "problems": [], "hint": ""}
    for line in _lines(body):
        m = LINE_RE.match(line)
        if not m:
            continue
        out["present"] = True
        text = m.group(1)
        if not text:
            out["problems"].append("the Failure states line is empty")
            return out
        if text.lower().startswith("none"):
            n = NONE_RE.match(text)
            if n:
                out["none"], out["reason"] = True, n.group(1)
            else:
                out["problems"].append("'none' needs a reason: Failure states: none (<reason>)")
            return out
        for part in (p.strip() for p in text.split(";")):
            if not part:
                continue
            e = ENTRY_RE.match(part)
            if not e:
                out["problems"].append(f"'{part}' is not '<state> -> <responder> by <deadline>'")
            else:
                out["states"].append({k: e.group(k).strip() for k in ("state", "responder", "deadline")})
        if not out["states"] and not out["problems"]:
            out["problems"].append("the Failure states line names no state")
        if out["states"] and not out["problems"]:
            # An older line is still valid; the hint only shows the current form and never adds a problem.
            # Checked on the whole line: ENTRY_RE's responder stops at the first ' by ', so it cannot show 'goes to'.
            low = text.lower()
            if "caught by" not in low or "goes to" not in low:
                out["hint"] = ("write each entry as '<state> -> caught by <event>, goes to <role> by <deadline>' "
                               "(the current form); this line is still accepted")
        return out
    return out


def problems(body) -> list[str]:
    """Why an item body does not carry a valid Failure states line; [] when it does."""
    got = parse(body)
    if not got["present"]:
        return ["no Failure states line"]
    return got["problems"]


def question(title: str, body) -> str:
    """The grill question for an item without a valid line ('' when it has one)."""
    why = problems(body)
    if not why:
        return ""
    return (f"Failure states for \"{title}\": {'; '.join(why)}. Which failure states does this item add "
            "(a failed, blocked or waiting stage, an error row, a 4xx/5xx route, a refused save, a model timeout, silence), "
            "and what responds to each, by when? A log line alone is not a response (P-4). "
            f"Put the answer in the item body as one line: {FORMAT}.")


def lint(body) -> list[str]:
    """The warnings for the checklist: why an item body has no valid Failure states line; [] when it has one."""
    return problems(body)
