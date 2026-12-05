"""Parser for prior-art.md files written by the Grill's prior-art search.

Pure text-in, data-out. Never evaluates or spawns anything and performs no I/O.
"""
import datetime
import re

STATUSES = {"done", "failed", "nothing-found"}
SOURCES = {"own-repos", "github-repos", "github-code", "npm", "pypi", "huggingface"}
LABELS = {"use", "adapt", "learn", "ignore"}

_HEADER_RE = re.compile(
    r"^searched: ([0-9]{4}-[0-9]{2}-[0-9]{2}) status: (done|failed|nothing-found)$"
)
_QUERY_RE = re.compile(r"^query ([^: ]+): (.+)$")
_RESULT_RE = re.compile(r"^result ([^: ]+): (.+)$")


class PriorArtError(ValueError):
    """Malformed prior-art.md. The message always starts with 'line <n>:'."""

    def __init__(self, lineno, line, reason):
        self.lineno = lineno
        self.line = line
        super().__init__(f"line {lineno}: {reason}: {line!r}")


def parse_prior_art(text):
    """Parse prior-art.md text into a dict.

    Returns {"searched": date, "status": str,
             "queries": [{"source", "text", "lineno"}],
             "results": [{"label", "name", "lineno"}]}.
    Raises PriorArtError with the 1-based line number on any malformed line.
    """
    lines = text.splitlines() or [""]
    first = lines[0].rstrip()
    m = _HEADER_RE.match(first)
    if not m:
        raise PriorArtError(
            1, first,
            "malformed header, expected 'searched: <ISO date> status: done|failed|nothing-found'",
        )
    try:
        searched = datetime.date.fromisoformat(m.group(1))
    except ValueError:
        raise PriorArtError(1, first, "invalid date")
    status = m.group(2)

    queries = []
    results = []
    for lineno, raw in enumerate(lines[1:], start=2):
        line = raw.rstrip()
        if not line:
            continue
        q = _QUERY_RE.match(line)
        if q:
            source = q.group(1)
            if source not in SOURCES:
                raise PriorArtError(lineno, line, f"unknown query source {source!r}")
            queries.append({"source": source, "text": q.group(2), "lineno": lineno})
            continue
        r = _RESULT_RE.match(line)
        if r:
            label = r.group(1)
            if label not in LABELS:
                raise PriorArtError(lineno, line, f"unknown result label {label!r}")
            results.append({"label": label, "name": r.group(2), "lineno": lineno})
            continue
        raise PriorArtError(lineno, line, "unrecognised line")

    return {"searched": searched, "status": status, "queries": queries, "results": results}
