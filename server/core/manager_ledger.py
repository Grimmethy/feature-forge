"""The feature manager's per-feature ledger: features/<slug>/manager.jsonl. Standard library only.

One append-only file per feature; the manager is its only writer. A row is one JSON object on one line with `at` (UTC, ISO) and `kind`:

  piece     {key, stage}                         where a piece is now
  friction  {id, waitsOn, state}                 a defect of the system that a piece waits on; state is open | in-flight | merged | live
  hit       {id}                                 the manager ran into that friction once more (written by add_hit)
  gate      {id, gateKind, evidence}             something only the owner can do (gateKind, because `kind` is the row's own kind)
  decision  {outcome, evidence}                  what the manager decided and on what
  filing    {event, text, item}                  why filing did or did not go on (held | released | skipped | prereq_ignored); written once each (file_next)

Nothing is stored that can be counted: a friction's hit count is the number of its `hit` rows, so two writers or a replay cannot disagree with the file.
friction_state folds the rows into the current list; premium_due only REPORTS that a friction reached PREMIUM_HITS hits. Premium is set by the caller through
the dashboard's premium-priority route, as manager.py _act does; this module calls no route.

Each row is written with ONE os.write on an O_APPEND descriptor (the approach of agent-manager python/dashboard/queue_events.py), so two appends never
interleave and a reader never sees half a line from this writer. A line that is not a JSON object is skipped and counted, never raised.

It is a library: no timer, no sleep loop, no poll. manager.tick calls it when an event wakes the manager. It does not touch .manager-ledger.jsonl
(manager.py's own write-ahead ledger).
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import store

FILE = "manager.jsonl"
KINDS = ("piece", "friction", "hit", "gate", "decision", "filing")
FRICTION_STATES = ("open", "in-flight", "merged", "live")
PREMIUM_HITS = 3
MAX_LINE_BYTES = 3500          # a single write under this size is appended whole on Linux local file systems


class LedgerError(ValueError):
    """A row that must not be written: an unknown kind, a missing field, an unknown friction state, or a line too long to append in one write."""


_REQUIRED = {"piece": ("key", "stage"), "friction": ("id", "state"), "hit": ("id",), "gate": ("id", "gateKind"), "decision": ("outcome",), "filing": ("event", "text")}


def path(slug: str, root: Path | None = None) -> Path:
    return store.feature_dir(slug, root) / FILE


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def append(slug: str, row: dict, root: Path | None = None, now: str | None = None) -> dict:
    """Append one row. Returns the row as written (with `at`). Raises LedgerError for a row that is not one of KINDS or lacks a required field."""
    if not isinstance(row, dict) or row.get("kind") not in KINDS:
        raise LedgerError(f"kind must be one of {', '.join(KINDS)}")
    missing = [k for k in _REQUIRED[row["kind"]] if row.get(k) in (None, "")]
    if missing:
        raise LedgerError(f"a {row['kind']} row needs {', '.join(missing)}")
    if row["kind"] == "friction" and row["state"] not in FRICTION_STATES:
        raise LedgerError(f"friction state must be one of {', '.join(FRICTION_STATES)}")
    out = {"at": now or _now(), **{k: v for k, v in row.items() if k != "at"}}
    line = (json.dumps(out, sort_keys=False) + "\n").encode("utf-8")
    if len(line) >= MAX_LINE_BYTES:
        raise LedgerError(f"the row is {len(line)} bytes; a row must stay under {MAX_LINE_BYTES} to be appended in one write")
    fd = os.open(str(path(slug, root)), os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
    try:
        os.write(fd, line)                                   # ONE write: the line is appended whole or not at all
    finally:
        os.close(fd)
    return out


def read(slug: str, root: Path | None = None) -> tuple[list[dict], int]:
    """(rows in file order, number of lines skipped because they are not a JSON object with a known kind). No file: ([], 0)."""
    try:
        text = path(slug, root).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], 0
    out, bad = [], 0
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if not isinstance(r, dict) or r.get("kind") not in KINDS:
            bad += 1
            continue
        out.append(r)
    return out, bad


def rows(slug: str, root: Path | None = None) -> list[dict]:
    return read(slug, root)[0]


def friction_state(slug: str, root: Path | None = None) -> list[dict]:
    """The current friction list, one entry per id in the order first seen: {id, waitsOn, state, hits, since, updated}. The newest friction row of an id
    gives its state and waitsOn; hits are counted from the hit rows of that id (a hit for an id with no friction row is not listed)."""
    by: dict[str, dict] = {}
    for r in rows(slug, root):
        if r["kind"] == "friction":
            cur = by.get(r["id"])
            if cur is None:
                cur = by[r["id"]] = {"id": r["id"], "waitsOn": None, "state": r["state"], "hits": 0, "since": r.get("at"), "updated": r.get("at")}
            cur["state"] = r["state"]
            if r.get("waitsOn") is not None:
                cur["waitsOn"] = r["waitsOn"]
            cur["updated"] = r.get("at")
        elif r["kind"] == "hit" and r["id"] in by:
            by[r["id"]]["hits"] += 1
    return list(by.values())


def add_hit(slug: str, friction_id: str, root: Path | None = None, now: str | None = None) -> int:
    """Record that the manager ran into this friction once more; returns its hit count afterwards. The friction must already have a row."""
    if not any(f["id"] == friction_id for f in friction_state(slug, root)):
        raise LedgerError(f"no friction row for {friction_id}: write the friction row first")
    append(slug, {"kind": "hit", "id": friction_id}, root, now)
    return next(f["hits"] for f in friction_state(slug, root) if f["id"] == friction_id)


def premium_due(slug: str, friction_id: str, root: Path | None = None) -> bool:
    """True when the friction has PREMIUM_HITS hits or more and is not fixed yet (state open or in-flight). It only reports: the caller sets premium."""
    f = next((x for x in friction_state(slug, root) if x["id"] == friction_id), None)
    return bool(f) and f["hits"] >= PREMIUM_HITS and f["state"] in ("open", "in-flight")


VOLATILE_FACT_KEYS = frozenset({"age", "ageMinutes", "elapsed", "elapsedMinutes", "minutes", "at", "since", "updated", "filed", "timestamp", "now", "bumped"})


def fingerprint(kind: str, slug: str, facts: dict) -> str:
    """A stable hash of the decision's kind, slug and facts. Volatile facts (elapsed minutes, age, timestamps) are left out."""
    stable = {k: v for k, v in (facts or {}).items() if k not in VOLATILE_FACT_KEYS}
    payload = json.dumps({"kind": kind, "slug": slug, "facts": stable}, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_fingerprints(ledger_path) -> set[str]:
    """The set of `fp` values in the ledger file, read once. A read failure is raised, not turned into an empty set."""
    text = Path(ledger_path).read_text(encoding="utf-8", errors="replace")
    out: set[str] = set()
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("fp"), str) and r["fp"]:
            out.add(r["fp"])
    return out
