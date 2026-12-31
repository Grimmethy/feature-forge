"""Carry owner decisions from earlier pieces into the pieces not yet filed.

This module is pure: it performs no I/O and holds no state. Every read of a
task record goes through the injected ``load_record`` callback, which maps a
task id to a record dict (or None when the record is missing).

Conventions:

* An item is a dict with ``"pieces"`` (ordered list of its earlier piece ids)
  and ``"dependsOn"`` (list of task ids).
* A piece's task record holds a ``"decisions"`` list of
  ``{"piece", "date", "decision"}`` dicts.
* A dependency task record holds ``"pieces"`` (its ordered piece ids).
"""

from __future__ import annotations

from typing import Callable, Iterable


def record_decision(decisions: Iterable[dict], piece: str, date: str, decision: str) -> list[dict]:
    """Return a new list with ``{piece, date, decision}`` appended.

    The input is never modified.  ``date`` is a ``YYYY-MM-DD`` string.
    """
    return list(decisions) + [{"piece": piece, "date": date, "decision": decision}]


def carried_decisions(item: dict, load_record: Callable[[str], dict | None]) -> list[dict]:
    """Collect decisions that apply to ``item``, each entry once.

    Order: the item's earlier pieces in piece order, then the pieces of each
    item named in ``dependsOn`` in that order.  A ``visited`` set of piece ids
    and item ids ends dependency cycles.  A missing record contributes nothing.
    """
    out: list[dict] = []
    visited_pieces: set[str] = set()
    visited_items: set[str] = set()

    def take(piece_ids: Iterable[str]) -> None:
        for piece_id in piece_ids:
            if piece_id in visited_pieces:
                continue
            visited_pieces.add(piece_id)
            record = load_record(piece_id) or {}
            out.extend(record.get("decisions") or [])

    take(item.get("pieces") or [])
    for dep_id in item.get("dependsOn") or []:
        if dep_id in visited_items:
            continue
        visited_items.add(dep_id)
        dep = load_record(dep_id) or {}
        take(dep.get("pieces") or [])
    return out


def render_carried(entries: Iterable[dict]) -> str:
    """One line per entry: ``Carried from <piece> (<date>): <decision>``.

    Returns an empty string when there are no entries.  No trailing newline.
    """
    lines = [f"Carried from {e['piece']} ({e['date']}): {e['decision']}" for e in entries]
    return "\n".join(lines)
