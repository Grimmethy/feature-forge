"""Title normaliser for proposal titles.

Strips FF-<digits> prefix and validates length and comment marks.
Comment marks copied from server/core/checklist.py:_clean_title.
"""
import re

# Copied from checklist.py:_clean_title
COMMENT_MARKS = ("<!--", "-->")

# Matches TITLE_CAP in checklist.py
MAX_TITLE_LENGTH = 120

# Prefix pattern: FF-<digits> followed by : or space or end of string
_PREFIX = re.compile(r"^FF-\d+(?::\s*|\s+|$)")


def op_label(raw):
    """Build an op label from the original title, shortened to 39 chars + ellipsis if > 40."""
    if len(raw) > 40:
        return raw[:39] + "…"
    return raw


def normalise_title(raw):
    """Normalise a proposal title.

    Returns (title, None) on success or (None, reason) on refusal.
    Every reason is prefixed with the op label from the original title.
    """
    label = op_label(raw)

    # Strip whitespace and FF-<digits> prefix
    title = " ".join(str(raw or "").split())
    title = _PREFIX.sub("", title).strip()

    # Check empty
    if not title:
        return (None, f"{label}: title is empty")

    # Check length
    if len(title) > MAX_TITLE_LENGTH:
        return (None, f"{label}: title is {len(title)} characters, max {MAX_TITLE_LENGTH}")

    # Check comment marks
    for mark in COMMENT_MARKS:
        if mark in title:
            return (None, f"{label}: title contains comment mark \"{mark}\"")

    return (title, None)
