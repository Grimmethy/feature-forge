"""Put each labelled line of a proposed item body on its own line (Grill proposals, 2026-12-13).

A model sometimes writes 'Failure states: ... Trigger: ... ACCEPTANCE: ... P-5: ... Milestone 1: in' as one line; the checks that read a labelled line
(failure_states.py, the readiness checks) then see no such line and refuse the item. This puts a line break before each known label that is not at the
start of a line. The whitespace before the label becomes the break; no word or other character is changed. A body whose labels are already at the
start of a line comes back identical. Pure text function: no I/O, no timers.
"""
from __future__ import annotations

import re

LABEL = r"(?:Failure states:|Trigger:|ACCEPTANCE:|P-\d+:|Milestone \d+:)"
# a label in the middle of a line: after non-space text and a run of blanks, and followed by a blank or the end of the line
MID_LINE = re.compile(rf"(?<=\S)[ \t]+(?={LABEL}(?:[ \t]|$))", re.I)
# only 'Failure states:' is case-insensitive in the readers (failure_states.LINE_RE); the others are written as shown
_CASE_SENSITIVE = re.compile(rf"(?:Trigger:|ACCEPTANCE:|P-\d+:|Milestone \d+:)")


def normalise(body: str) -> str:
    """The body with a line break before each known label that is not at the start of a line."""
    def repl(m: re.Match) -> str:
        label = m.string[m.end():m.end() + 24]
        if re.match(r"failure states:", label, re.I) or _CASE_SENSITIVE.match(label):
            return "\n"
        return m.group(0)
    return MID_LINE.sub(repl, body)
