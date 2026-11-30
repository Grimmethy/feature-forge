"""The dependency ids of a checklist item, as the Add item form and the API send them. Standard library only.

The form sends ONE text field ("FF-1" or "FF-1, FF-3"); API callers send a list. Until 2026-11-30 the route did list(value), which turns the text
"FF-1" into ['F', 'F', '-', '1']: every dependency typed into the form was refused or lost. normalize_deps gives one list of id strings for both.
Whether each id is a real item is checked where it was before (checklist._clean_deps).
"""
import re


def normalize_deps(value) -> list[str]:
    """None -> []; text is split on commas and spaces; a list has its entries stripped and empty ones dropped. Anything else, or a list entry that
    is not text, raises ValueError."""
    if value is None:
        return []
    if isinstance(value, str):
        return [p for p in re.split(r"[,\s]+", value.strip()) if p]
    if isinstance(value, list):
        out = []
        for entry in value:
            if not isinstance(entry, str):
                raise ValueError("deps must be a string or a list of strings")
            if entry.strip():
                out.append(entry.strip())
        return out
    raise ValueError("deps must be a string or a list of strings")
