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


# A piece id is one digit, one lowercase letter, then an optional trailing digit
# (1a, 2b, 3b1). It is anchored at both ends, so 10x does not match.
ID_RE = re.compile(r"^\d[a-z]\d?$")

# A full stop followed by whitespace or end of text. 1.2 is not a cut point.
_FULL_STOP = re.compile(r"\.(?=\s|$)")


def is_id_only(title, piece_id):
    """True when the title is empty or equals the piece id."""
    text = " ".join(str(title or "").split())
    if not text:
        return True
    return text == str(piece_id or "").strip()


def title_from_body(body):
    """Cut the body at its first full stop or colon, whichever comes first."""
    text = str(body or "")
    cuts = []
    m = _FULL_STOP.search(text)
    if m:
        cuts.append(m.start())
    colon = text.find(":")
    if colon != -1:
        cuts.append(colon)
    if cuts:
        text = text[:min(cuts)]
    return " ".join(text.split())


def resolve_piece_title(title, piece_id, body):
    """Return (title, None), (derived_title, None), or (None, reason).

    A real title passes through unchanged. An id-only title is replaced by
    the body's first sentence, run through normalise_title so the length and
    comment-mark rules stay in one place. If the body yields nothing, the
    result is (None, reason) and the caller must refuse the piece.
    """
    if not is_id_only(title, piece_id):
        return (title, None)
    derived = title_from_body(body)
    if not derived:
        return (None, f"piece {piece_id}: title is only its id and the body yields no title")
    return normalise_title(derived)
