"""The dependency ids of a checklist item, as the Add item form and the API send them. Standard library only.

The form sends ONE text field ("FF-1" or "FF-1, FF-3"); API callers send a list. Until 2026-11-30 the route did list(value), which turns the text
"FF-1" into ['F', 'F', '-', '1']: every dependency typed into the form was refused or lost. normalize_deps gives one list of id strings for both:
text is split on commas/whitespace, list entries are stringified and stripped, empties are dropped and duplicates removed in first-seen order.
validate_deps reports which ids are not in a set of known ids (it never raises).
Strict per-id validation (id format, real item) is still done where it was before (checklist._clean_deps).
"""
import re

_MSG = "deps must be a string or a list of strings"


def normalize_deps(value) -> list[str]:
    """None -> []; text is split on commas and whitespace; a list has each entry str()-ed and stripped. Empties are dropped and duplicates removed
    (first-seen order kept). Any other type raises ValueError."""
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[,\s]+", value.strip())
    elif isinstance(value, list):
        parts = [str(entry).strip() for entry in value]
    else:
        raise ValueError(_MSG)
    out = []
    seen = set()
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def validate_deps(ids, known_ids) -> list[str]:
    """Return the ids not present in known_ids, in input order (exact match, duplicates kept, never raises)."""
    known = set(known_ids)
    return [i for i in ids if i not in known]
