"""Parser for prior-art.md files written by the prior-art search.

Two formats are read (owner decision 2026-12-06, option 3: both for one release, aiming at the contract format):

- the contract format the search writes today (agent-manager src/search/feature-search.js):
      searched: <ISO date> status: done|failed|nothing-found
      queries:
      - <source>: <text>                       (source: own-repos, github-repos, github-code, npm, pypi, huggingface, scouted)
      - model: <step> (failed: <why>)           (a model step that did not run or failed; kept as a failure line)
      rows:
      - <name> <url> | label: <use|adapt|learn|ignore> | license: <x> | stars: <n|unknown> | last commit: <date|unknown> | reason: <text>
- the older line format: 'query <source>: <text>' and 'result <label>: <name>'.

Pure text-in, data-out. Never evaluates or spawns anything; load_prior_art is the only function that reads a file.
"""
import datetime
import re
from pathlib import Path

STATUSES = {"done", "failed", "nothing-found"}
SOURCES = {"own-repos", "github-repos", "github-code", "npm", "pypi", "huggingface", "scouted"}
LABELS = {"use", "adapt", "learn", "ignore"}

_HEADER_RE = re.compile(
    r"^searched: ([0-9]{4}-[0-9]{2}-[0-9]{2}) status: (done|failed|nothing-found)$"
)
_QUERY_RE = re.compile(r"^query ([^: ]+): (.+)$")
_RESULT_RE = re.compile(r"^result ([^: ]+): (.+)$")
_SECTION_RE = re.compile(r"^(queries|rows):$")
_LIST_QUERY_RE = re.compile(r"^- ([a-z][a-z-]*): (.+)$")
_ROW_FIELDS = ("label", "license", "stars", "last commit", "reason")


class PriorArtError(ValueError):
    """Malformed prior-art.md. The message always starts with 'line <n>:'."""

    def __init__(self, lineno, line, reason):
        self.lineno = lineno
        self.line = line
        super().__init__(f"line {lineno}: {reason}: {line!r}")


def _parse_row(lineno, line):
    """'- <name> <url> | label: L | license: X | stars: N | last commit: D | reason: R' -> result dict."""
    parts = line[2:].split(" | ")
    head = parts[0].strip()
    if " " not in head:
        raise PriorArtError(lineno, line, "row has no '<name> <url>' before the first ' | '")
    name, url = head.rsplit(" ", 1)
    fields = {}
    for i, seg in enumerate(parts[1:], start=1):
        key, sep, value = seg.partition(": ")
        if not sep or key not in _ROW_FIELDS:
            raise PriorArtError(lineno, line, f"unknown row field {seg!r}")
        if key == "reason":
            # the reason is the last field; a ' | ' inside it belongs to it
            fields[key] = " | ".join([value] + parts[i + 1:])
            break
        fields[key] = value
    for key in ("label", "license", "stars", "last commit", "reason"):
        if key not in fields:
            raise PriorArtError(lineno, line, f"row is missing '{key}'")
    label = fields["label"]
    if label not in LABELS:
        raise PriorArtError(lineno, line, f"unknown result label {label!r}")
    stars = fields["stars"]
    return {
        "label": label, "name": name, "lineno": lineno, "url": url,
        "license": fields["license"],
        "stars": int(stars) if stars.isdigit() else None,
        "last_commit": None if fields["last commit"] == "unknown" else fields["last commit"],
        "reason": fields["reason"],
    }


def parse_prior_art(text):
    """Parse prior-art.md text into a dict.

    Returns {"searched": date, "status": str,
             "queries": [{"source", "text", "lineno"}],
             "results": [{"label", "name", "lineno", and for contract rows "url", "license", "stars", "last_commit", "reason"}],
             "failures": [{"step", "text", "lineno"}]}   # '- model: ...' lines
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

    queries, results, failures = [], [], []
    section = None
    for lineno, raw in enumerate(lines[1:], start=2):
        line = raw.rstrip()
        if not line:
            continue
        s = _SECTION_RE.match(line)
        if s:
            section = s.group(1)
            continue
        if line.startswith("- "):
            if section == "rows":
                results.append(_parse_row(lineno, line))
                continue
            if section == "queries":
                q = _LIST_QUERY_RE.match(line)
                if not q:
                    raise PriorArtError(lineno, line, "unrecognised query line")
                source, body = q.group(1), q.group(2)
                if source == "model":
                    step = body.split(" (", 1)[0].rstrip(":")
                    failures.append({"step": step, "text": body, "lineno": lineno})
                    continue
                if source not in SOURCES:
                    raise PriorArtError(lineno, line, f"unknown query source {source!r}")
                queries.append({"source": source, "text": body, "lineno": lineno})
                continue
            raise PriorArtError(lineno, line, "list line outside a 'queries:' or 'rows:' section")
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

    return {"searched": searched, "status": status, "queries": queries, "results": results, "failures": failures}


def load_prior_art(path):
    """Read features/<slug>/prior-art.md and say what state it is in.

    Returns {"state": "no-search" | "error" | "failed" | "nothing-found" | "done", "parsed": dict | None, "error": str | None}.
    A missing file is no-search; a malformed file is error (never nothing-found); status failed stays failed.
    """
    p = Path(path)
    if not p.is_file():
        return {"state": "no-search", "parsed": None, "error": None}
    try:
        parsed = parse_prior_art(p.read_text(encoding="utf-8"))
    except PriorArtError as e:
        return {"state": "error", "parsed": None, "error": str(e)}
    return {"state": parsed["status"], "parsed": parsed, "error": None}
