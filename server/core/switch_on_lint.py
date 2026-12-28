"""The 'Switch-on:' line of a checklist item that starts switched off (dry-run, off by default, practice first).

Pure functions over text; standard library only; no I/O, no timers, no globals. The input is not mutated.

An item that says something starts off needs one line:

    Switch-on: <safe or ask> -> <who> when <event>

The same trigger words inside a double-quoted span, a '>' quote line or a fenced code block do not count, and neither
do sentences that say 'already', 'exists' or 'existing' (heuristic: those describe something already in place).
"""
from __future__ import annotations

import re

TRIGGER_RE = re.compile(r"starts off|starts switched off|off by default|dry-run|dry run|practice first", re.I)
EXISTING_RE = re.compile(r"\b(already|exists|existing)\b", re.I)
SWITCH_RE = re.compile(r"^Switch-on:\s*(safe|ask)\s*->\s*\S.*\bwhen\b\s+\S", re.I)
QUOTE_RE = re.compile(r'"[^"]*"')
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;])\s+")

EXAMPLE = "Switch-on: ask -> <who> when <event>"


def _lines(body) -> list[str]:
    if isinstance(body, str):
        return body.split("\n")
    return [str(x) for x in (body or [])]


def _has_trigger(lines: list[str]) -> bool:
    in_fence = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or stripped.startswith(">") or SWITCH_RE.match(stripped):
            continue
        text = QUOTE_RE.sub(" ", stripped)
        for sentence in SENTENCE_SPLIT_RE.split(text):
            if TRIGGER_RE.search(sentence) and not EXISTING_RE.search(sentence):
                return True
    return False


def problems(body) -> list[str]:
    """Why an item body says something starts off without a Switch-on line; [] when it does not need one or has one."""
    lines = _lines(body)
    if not _has_trigger(lines):
        return []
    if any(SWITCH_RE.match(line.strip()) for line in lines):
        return []
    return [
        "this item says something starts off (off by default, dry-run or practice first) but has no Switch-on line; "
        f"add one line like: {EXAMPLE}"
    ]
