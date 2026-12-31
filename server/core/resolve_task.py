"""Resolve a stored task ID to its full form.

When a checklist item stores a truncated or partial task ID, this module can
recover the full ID by matching against the pipeline's queue states and
archives. Used as a fallback by status.find_task when an exact lookup fails.

Returns {"resolved": str, "candidates": [str]} where:
- resolved: the full ID if found (exact match, unique prefix, or title match)
            or the stored_id if unresolved
- candidates: list of possible matches (empty if exact match found)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import status

QUEUE_STATES = status.QUEUE_STATES


_SCAN = None     # a dict while scan_session() is open: folder listings and titles read once, shared by every lookup of one sweep


class scan_session:
    """Context manager: inside it each queue folder is listed once and each record's title is read once, however many task ids are looked up.
    A check-off sweep looks up every unresolved id of every feature; without this each miss re-lists and re-reads the whole pipeline (minutes)."""
    def __enter__(self):
        global _SCAN
        self._outer = _SCAN
        if _SCAN is None:
            _SCAN = {"dirs": {}, "titles": {}}
        return self

    def __exit__(self, *exc):
        global _SCAN
        _SCAN = self._outer


def _stems(directory: Path) -> list[tuple[str, Path]]:
    """[(stem, path)] of the json files of one folder (cached inside a scan session)."""
    key = str(directory)
    if _SCAN is not None and key in _SCAN["dirs"]:
        return _SCAN["dirs"][key]
    out = [(p.stem, p) for p in directory.glob("*.json")] if directory.is_dir() else []
    if _SCAN is not None:
        _SCAN["dirs"][key] = out
    return out


def _title(path: Path) -> str:
    key = str(path)
    if _SCAN is not None and key in _SCAN["titles"]:
        return _SCAN["titles"][key]
    try:
        title = str(json.loads(path.read_text(encoding="utf-8")).get("title") or "")
    except (OSError, ValueError, AttributeError):
        title = ""
    if _SCAN is not None:
        _SCAN["titles"][key] = title
    return title


def _folders(pipeline_path: Path) -> list[Path]:
    dirs = [pipeline_path / "queue" / state for state in QUEUE_STATES]
    dirs += [d for d in sorted(pipeline_path.glob("done/_archived*")) if d.is_dir()]
    return dirs


def resolveTaskId(pipeline_dir: str | Path, stored_id: str) -> dict[str, Any]:
    """Resolve a stored task ID to its full form.

    Tries, in order:
    1. Exact match in any queue state or archive
    2. Unique prefix match across all queue states and archives
    3. Title match (fuzzy)

    Returns {"resolved": str, "candidates": [str]}.
    """
    folders = _folders(Path(pipeline_dir))
    files = [(stem, p) for d in folders for stem, p in _stems(d)]
    for stem, _p in files:
        if stem == stored_id:
            return {"resolved": stem, "candidates": []}
    candidates: list[str] = []
    for stem, _p in files:
        if stem.startswith(stored_id) and stem != stored_id and stem not in candidates:
            candidates.append(stem)
    if len(candidates) == 1:
        return {"resolved": candidates[0], "candidates": candidates}
    needle = stored_id.lower()
    for stem, p in files:
        if stem in candidates:
            continue
        if needle in _title(p).lower():
            candidates.append(stem)
    if len(candidates) == 1:
        return {"resolved": candidates[0], "candidates": candidates}
    return {"resolved": stored_id, "candidates": candidates}
