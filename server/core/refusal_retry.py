"""Refusal-retry decisions: when may a refused file-next intent be tried again?

Pure helpers, standard library only, no I/O. Nothing imports this module yet (step 1 of 4): callers move to it in step 2.

Outcome classes (plain strings):
  filed            the intent was filed; it blocks re-decision for the whole window
  refused-fixable  refused for a reason that can change (e.g. the repo is not registered yet); it blocks only while its
                   precondition still fails, so it is retried as soon as the precondition holds
  error            failed for an unknown or unfixable reason; it blocks for the whole window, whatever the precondition says

Reason codes (internal, colon-form; do not reuse the shape of the Grill 'refused:' strings in grill_model.py):
  refused:repo-not-registered   the target repo is not registered on this machine
  refused:repo-label            the target repo label is missing or unknown
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

# Outcome classes.
FILED = "filed"
REFUSED_FIXABLE = "refused-fixable"
ERROR = "error"
OUTCOMES = (FILED, REFUSED_FIXABLE, ERROR)

# Reason codes.
REASON_REPO_NOT_REGISTERED = "refused:repo-not-registered"
REASON_REPO_LABEL = "refused:repo-label"
REASONS = (REASON_REPO_NOT_REGISTERED, REASON_REPO_LABEL)

# Must match DEDUP_HOURS in server/core/manager.py (line 47) until step 2 moves callers over to this module.
DEDUP_HOURS = 24

# The owner-note line text written by manager.py for a refused filing (see manager.py:332).
OWNER_NOTE_MARK = "OWNER: not filed automatically"


def blocks_redecision(rows, key, now: datetime, dedup_hours: float, precondition_ok: bool) -> bool:
    """True when an intent for `key` must not be decided again yet.

    `rows` is an iterable of mappings with 'key', 'outcome' and 'ts' (a timezone-aware datetime). Only rows for `key` whose
    ts is within `dedup_hours` of `now` are considered. Per outcome:
      filed            blocks
      error            blocks, whatever precondition_ok says
      refused-fixable  blocks only while precondition_ok is False
      anything else    blocks (fail closed)
    """
    window = timedelta(hours=dedup_hours)
    for row in rows:
        if row.get("key") != key:
            continue
        ts = row.get("ts")
        if ts is None or abs(now - ts) >= window:
            continue
        outcome = row.get("outcome")
        if outcome == REFUSED_FIXABLE:
            if not precondition_ok:
                return True
            continue
        # filed, error, and any unknown outcome all block for the whole window.
        return True
    return False


def clear_owner_note(text: str, unit_key: str) -> str:
    """Remove only the 'OWNER: not filed automatically' line that belongs to `unit_key`.

    A line matches when it contains OWNER_NOTE_MARK and `unit_key` as a whole token: the key must not be preceded or
    followed by a word character, '/' or '-', so 'FF-2' does not match 'FF-20' or 'FF-2/2b'. Every other line is kept
    byte-for-byte, including its line ending. Returns the input unchanged when no line matches.
    """
    lines = text.splitlines(keepends=True)
    key_pattern = re.compile(r"(?<![\w/-])" + re.escape(unit_key) + r"(?![\w/-])")
    kept = [line for line in lines if not (key_pattern.search(line) and OWNER_NOTE_MARK in line)]
    if len(kept) == len(lines):
        return text
    return "".join(kept)
