"""Rank changes: today's moves and undo.

Public API:
- today_moves(moves_path) -> list[dict]  (newest-first by timestamp)
- undo_move(entry_id, old_rank, *, fetch_fn=None, create_pin_fn=None) -> dict

Failure states (all return a dict with a ``status`` key, never raise):
- missing file            -> today_moves returns [] and logs a warning
- unreadable file         -> today_moves returns [] and logs a warning with filename
- upstream fetch failed   -> undo_move returns {status: "error", entry_id, error}
- upstream pin failed     -> undo_move returns {status: "error", entry_id, error}
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

MOVES_FILE_DEFAULT = os.path.expanduser("~/.local/state/pipeline-ops/feature-rank-moves.jsonl")


def today_moves(moves_path: str | None = None) -> list[dict]:
    """Return today's rank moves newest-first by timestamp.

    Missing file -> [] (logged as warning). Unreadable file -> [] (logged with filename).
    Malformed JSONL lines are silently skipped (defensive).
    """
    path = moves_path or MOVES_FILE_DEFAULT
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        log.warning("rank_changes: moves file not found: %s", path)
        return []
    except (OSError, PermissionError) as exc:
        log.warning("rank_changes: cannot read moves file %s: %s", path, exc)
        return []

    today = datetime.now(timezone.utc).date()
    results: list[dict] = []
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or "timestamp" not in entry:
            continue
        try:
            ts = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        if ts.date() == today:
            results.append(entry)

    results.sort(key=lambda e: e.get("timestamp", ""), reverse=True)
    return results


def _default_fetch(entry_id: str, old_rank: int) -> dict:
    raise RuntimeError("rank_changes: fetch_fn not configured; wire the order route before using undo_move()")


def _default_create_pin(note: str, entry_id: str, body: str, assignee: str) -> dict:
    raise RuntimeError("rank_changes: create_pin_fn not configured; wire the pin route before using undo_move()")


def undo_move(entry_id: str, old_rank: int, *,
              fetch_fn=None, create_pin_fn=None) -> dict:
    """Undo a rank change: post the old position and create a pin with note='owner undo'.

    Returns ``{"status": "success", "entry_id": ..., "note": "owner undo"}`` on success,
    or ``{"status": "error", "entry_id": ..., "error": <message>}`` on failure.
    """
    fetch = fetch_fn if fetch_fn is not None else _default_fetch
    create_pin = create_pin_fn if create_pin_fn is not None else _default_create_pin
    try:
        fetch(entry_id, old_rank)
        create_pin("owner undo", entry_id, "", "")
    except Exception as exc:  # noqa: BLE001 - surface upstream failures as a status dict
        return {"status": "error", "entry_id": entry_id, "error": str(exc)}
    return {"status": "success", "entry_id": entry_id, "note": "owner undo"}
