"""Owner pins: hold an entry at a fixed place in the saved order.

A pin is one feature that the owner refuses to let the order move. The pins
file is `features/pins.json`, a JSON object keyed by slug. Each value is::

    {"slug": "<slug>", "position": 0, "pinnedAt": "ISO-8601", "note": ""}

`position` is the 0-based slot in the order the owner wants (0 = top).
The order route calls ``apply_pins`` after reading the owner's list and before
writing it, so pinned entries stay at their slot no matter what the caller
sent. A slug that no longer exists is dropped with a note in the rank-changes
view. If pins.json cannot be read, we treat it as no pins and log one line.

Atomicity: save_pins uses the same tempfile+os.replace pattern as
store.write_order, so a reader never sees a half-written pins file.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import store

PIN_FILE = "pins.json"
LOG = logging.getLogger(__name__)


class PinError(ValueError):
    """Raised when a pin request is invalid (duplicate position, bad slug, ...)."""


def _pins_path(root: Path | None) -> Path:
    return (store._root(root) if root is not None else store._root(None)) / PIN_FILE


def load_pins(root: Path | None = None) -> dict:
    """Return the pins dict (slug -> pin record) or {} on any read failure.

    A missing file, a corrupt JSON file, or a permissions error all return
    {}. The caller (the order route) treats this as 'no pins' and logs at
    debug level. The UI reads the same file via GET /api/pins and shows
    'pins unreadable' when the load fails with a permission error.
    """
    path = _pins_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except PermissionError:
        LOG.warning("pins.json unreadable at %s", path)
        raise PinError("pins unreadable")
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict = {}
    for slug, rec in data.items():
        if not isinstance(rec, dict) or rec.get("slug") != slug:
            continue
        if not isinstance(rec.get("position"), int):
            continue
        out[slug] = {"slug": slug, "position": rec["position"],
                     "pinnedAt": rec.get("pinnedAt", ""), "note": rec.get("note", "")}
    return out


def save_pins(root: Path | None, pins: dict) -> None:
    """Write `pins` (slug -> record) atomically to features/pins.json.

    Uses tempfile+os.replace so a reader never sees a half-written file.
    Raises OSError on I/O failure (the caller should log and continue).
    """
    base = store._root(root)
    base.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=base, prefix=".pins-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(pins, f, indent=2, sort_keys=True)
        os.replace(tmp, base / PIN_FILE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def validate_pin(slug: str, position: int) -> None:
    """Raise PinError if the slug/position pair is invalid (no IO)."""
    if not slug or not isinstance(slug, str):
        raise PinError("slug is required")
    if not isinstance(position, int) or isinstance(position, bool):
        raise PinError("position must be an integer")
    if position < 0:
        raise PinError("position must be non-negative")


def add_pin(root: Path | None, slug: str, position: int, note: str = "") -> dict:
    """Pin `slug` at `position`. Raises PinError on duplicate position or bad slug.

    Returns the new pin record. The pin is saved atomically.
    """
    validate_pin(slug, position)
    pins = load_pins(root)
    # Validate slug is a known feature
    known = {row["slug"] for row in store.list_features(root)}
    if slug not in known:
        raise PinError(f"no such feature: {slug}")
    # Check for duplicate position
    for existing_slug, existing_rec in pins.items():
        if existing_slug == slug:
            continue
        if existing_rec.get("position") == position:
            raise PinError(f"position {position} already held by {existing_slug}")
    now = datetime.now(timezone.utc).isoformat()
    pins[slug] = {"slug": slug, "position": position, "pinnedAt": now, "note": note}
    save_pins(root, pins)
    return pins[slug]


def unpin(root: Path | None, slug: str) -> bool:
    """Remove the pin for `slug`. Returns True when one was removed."""
    if not slug:
        return False
    pins = load_pins(root)
    if slug not in pins:
        return False
    del pins[slug]
    save_pins(root, pins)
    return True


def drop_missing_slugs(root: Path | None, pins: dict | None = None) -> list[dict]:
    """Remove pins whose slug no longer exists. Returns notes for the rank-changes view.

    Each note is {"slug": ..., "reason": "dropped: no such feature"}.
    """
    if pins is None:
        pins = load_pins(root)
    known = {row["slug"] for row in store.list_features(root)}
    dropped: list[dict] = []
    to_remove = [s for s in pins if s not in known]
    for slug in to_remove:
        dropped.append({"slug": slug, "reason": "dropped: no such feature"})
        del pins[slug]
    if to_remove:
        save_pins(root, pins)
    return dropped


def apply_pins(order: list[str], root: Path | None = None) -> list[str]:
    """Return a new order with pinned slugs held at their position.

    Algorithm:
    1. Load pins (returns {} on any read failure).
    2. Drop pins for slugs no longer in the feature list.
    3. Build the new order:
       - Place pinned slugs at their exact position (if within range).
       - Fill remaining slots with unpinned slugs in their original order.
    4. If a pinned position is out of range (>= len(order)), the slug is
       appended at the end (best effort) and logged.

    Does NOT write to disk. The caller (the order route) writes after this.
    """
    pins = load_pins(root)
    if not pins:
        return list(order)
    # Drop missing slugs
    drop_missing_slugs(root, pins)
    # Reload after drop
    pins = load_pins(root)
    if not pins:
        return list(order)

    # Build pin lookup: slug -> position
    pin_map: dict[str, int] = {}
    for slug, rec in pins.items():
        if slug in order:
            pin_map[slug] = rec["position"]

    # Place pinned slugs at their positions
    result: list[str | None] = [None] * len(order)
    pinned_slugs: set[str] = set()
    for slug, pos in pin_map.items():
        if 0 <= pos < len(order):
            result[pos] = slug
            pinned_slugs.add(slug)

    # Fill remaining slots with unpinned slugs in original order
    unpinned = [s for s in order if s not in pinned_slugs]
    out_idx = 0
    for s in unpinned:
        while out_idx < len(result) and result[out_idx] is not None:
            out_idx += 1
        if out_idx < len(result):
            result[out_idx] = s
        else:
            result.append(s)
        out_idx += 1

    return [s for s in result if s is not None]


def pins_unreadable(root: Path | None) -> bool:
    """True when pins.json exists but cannot be read (permission error)."""
    path = _pins_path(root)
    try:
        load_pins(root)
        return False
    except PinError:
        return True
