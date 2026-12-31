"""Rank changes: today's moves and undo.

Public API:
- today_moves(moves_path) -> list[dict]  (newest first)
- undo_move(root, slug, old_rank=None, old_index=None) -> dict

The ranking writes rows {slug, from, to, reason, event, at} (and optionally fromIndex).
today_moves answers them as {entry_id, old_rank, new_rank, old_index, reason, event, at}.
"Today" is the machine's local day.

Failure states:
- missing or unreadable moves file -> today_moves returns [] and logs a warning
- malformed line, row without slug, row with no usable time -> that row is skipped
- undo of an unknown slug -> UnknownEntry (a ValueError); nothing is written
- undo refused by the pins -> pins.PinError propagates; the order is left as it was
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

from server.core import order_moves, pins, rank_push, store

log = logging.getLogger(__name__)

MOVES_FILE_DEFAULT = os.path.expanduser("~/.local/state/pipeline-ops/feature-rank-moves.jsonl")
UNDO_NOTE = "owner undo"


class UnknownEntry(ValueError):
    """The slug to undo is not a known feature."""


def _parse_time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        ts = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts.astimezone()  # a naive time is taken as local


def today_moves(moves_path: str | None = None) -> list[dict]:
    """Return today's (local day) rank moves, newest first."""
    path = moves_path or MOVES_FILE_DEFAULT
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        log.warning("rank_changes: moves file not found: %s", path)
        return []
    except OSError as exc:
        log.warning("rank_changes: cannot read moves file %s: %s", path, exc)
        return []

    today = datetime.now().astimezone().date()
    found: list[tuple[datetime, dict]] = []
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        at = row.get("at") if row.get("at") is not None else row.get("timestamp")
        ts = _parse_time(at)
        slug = row.get("slug") if row.get("slug") is not None else row.get("entry_id")
        if ts is None or not isinstance(slug, str) or not slug:
            continue
        if ts.date() != today:
            continue
        found.append((ts, {
            "entry_id": slug,
            "old_rank": row.get("from"),
            "new_rank": row.get("to"),
            "old_index": row.get("fromIndex"),
            "reason": row.get("reason"),
            "event": row.get("event"),
            "at": at,
        }))
    found.sort(key=lambda p: p[0], reverse=True)
    return [m for _, m in found]


def undo_move(root: Path | None, slug: str, old_rank: int | None = None,
              old_index: int | None = None) -> dict:
    """Put `slug` back where it was and pin it there with the note 'owner undo'.

    Raises UnknownEntry for an unknown slug and pins.PinError when the pin is refused;
    in both cases the order file is untouched.
    """
    current = store.read_order(root)
    known = set(current) | {row["slug"] for row in store.list_features(root)}
    if slug not in known:
        raise UnknownEntry(f"no such feature: {slug}")
    order = [s for s in current if s != slug]
    if old_index is not None:
        idx = old_index
    elif old_rank is not None:
        idx = old_rank - 1
    else:
        raise ValueError("old_index or old_rank is required")
    idx = max(0, min(idx, len(order)))
    order.insert(idx, slug)
    pins.add_pin(root, slug, position=idx, note=UNDO_NOTE)  # may raise PinError before any write
    final = pins.apply_pins(order, root)
    store.write_order(root, final)
    order_moves.record(root, current, final, "screen")
    rank_push.push(root)
    return {"status": "success", "entry_id": slug, "note": UNDO_NOTE, "index": idx}
