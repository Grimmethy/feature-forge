"""Who moved a feature: one line per moved entry each time an order is saved. Standard library only.

record(root, old, new, by) appends {slug, from, to, by, at} to <features>/.order-moves.jsonl (from and to are ranks, 1 = top). `by` is what the caller of
POST /api/features/order says: "screen" (the Feature Forge page), "ranking" (the automatic ranking) or "session" (a script). Anything else, or nothing, is
"unknown": a move is never counted as the owner's by guess.

Failure states:
- the log cannot be written -> a warning is logged and 0 is returned; the saved order stands
"""
from __future__ import annotations

import json
import logging
from bisect import bisect_left
from datetime import datetime, timezone
from pathlib import Path

from . import store

log = logging.getLogger(__name__)

MOVES_FILE = ".order-moves.jsonl"
ACTORS = ("screen", "ranking", "session")


def moved(old: list[str], new: list[str]) -> list[str]:
    """The entries that were moved, not the ones they pushed aside: those in both orders and outside the longest run that kept its relative order."""
    was = {s: i for i, s in enumerate(old)}
    both = [s for s in new if s in was]
    tails: list[int] = []      # old places that end the best run of each length
    ends: list[int] = []       # index in `both` of each of those
    back = [-1] * len(both)
    for i, s in enumerate(both):
        k = bisect_left(tails, was[s])
        back[i] = ends[k - 1] if k else -1
        tails[k:k + 1] = [was[s]]
        ends[k:k + 1] = [i]
    kept, i = set(), ends[-1] if ends else -1
    while i >= 0:
        kept.add(both[i])
        i = back[i]
    return [s for s in both if s not in kept]


def record(root: Path | None, old: list[str], new: list[str], by=None) -> int:
    """Append one line per moved entry; answers how many."""
    slugs = moved(old, new)
    if not slugs:
        return 0
    actor = by if isinstance(by, str) and by in ACTORS else "unknown"
    at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    lines = [json.dumps({"slug": s, "from": old.index(s) + 1, "to": new.index(s) + 1, "by": actor, "at": at}) + "\n" for s in slugs]
    try:
        with open(store._root(root) / MOVES_FILE, "a", encoding="utf-8") as f:
            f.write("".join(lines))
    except OSError as exc:
        log.warning("order_moves: %d move(s) not recorded: %s", len(slugs), exc)
        return 0
    return len(slugs)
