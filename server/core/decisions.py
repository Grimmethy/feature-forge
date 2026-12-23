"""Decision list storage, validation, and save event.

Decision lists are stored one JSON file per list under ``decisions/<list-id>.json``.
Each list has a title, a mode (shadow or live), a model, and a list of decisions.
Each decision references an entry slug (and optional item ids or a group name),
records who decided, when, and a class (normal or hard-stop).

Validation happens on save.  The hard-stop flag is owner-only; a keyword
suggestion (money / outward / discard) is returned separately and never
sets it.

save_list emits a ``decision-list-saved`` event by calling every registered
handler exactly once.  Handlers can be registered / unregistered so that
teardown is possible.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

# server/core/decisions.py -> server/core -> server -> repo (same root as store.DEFAULT_ROOT and grill.PROTOCOL_PATH).
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DECISIONS_DIR = os.path.join(_REPO_ROOT, "decisions")
_VALID_MODES = ("shadow", "live")
_VALID_CLASSES = ("normal", "hard-stop")
_HARD_STOP_KEYWORDS = ("money", "outward", "discard")


# ---------------------------------------------------------------------------
# Data shapes (dicts)
# ---------------------------------------------------------------------------

def _new_list_id() -> str:
    return uuid.uuid4().hex


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug_for(entry: Dict[str, Any]) -> Optional[str]:
    """Return the entry slug from a touches payload, or None."""
    slug = entry.get("touches", {}).get("slug")
    if slug:
        return slug
    return entry.get("touches", {}).get("group")


def _entry_exists(slug: str) -> bool:
    """Check whether an entry (feature folder) exists by slug."""
    if not slug:
        return False
    return os.path.isdir(os.path.join(_REPO_ROOT, "features", slug))


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class DecisionValidationError(ValueError):
    """Raised when a decision list fails validation on save."""


def _validate_list(data: Dict[str, Any], owner: str) -> None:
    """Validate *data* in-place.  Raises ``DecisionValidationError`` on issues."""
    if not data.get("title"):
        raise DecisionValidationError("list title is required")

    mode = data.get("mode", "shadow")
    if mode not in _VALID_MODES:
        raise DecisionValidationError(
            f"mode must be one of {', '.join(_VALID_MODES)}"
        )

    decisions = data.get("decisions", [])
    if not isinstance(decisions, list):
        raise DecisionValidationError("decisions must be a list")

    for i, dec in enumerate(decisions):
        text = dec.get("text", "").strip() if isinstance(dec.get("text"), str) else ""
        if not text:
            raise DecisionValidationError(
                f"decision[{i}]: text must be non-empty"
            )

        touches = dec.get("touches", {})
        slug = touches.get("slug")
        group = touches.get("group")
        if not slug and not group:
            raise DecisionValidationError(
                f"decision[{i}]: touches must name a slug or a group"
            )
        if slug and not _entry_exists(slug):
            raise DecisionValidationError(
                f"decision[{i}]: touches slug '{slug}' does not match any "
                f"existing entry (no features/{slug} folder)"
            )

        cls = dec.get("class", "normal")
        if cls not in _VALID_CLASSES:
            raise DecisionValidationError(
                f"decision[{i}]: class must be one of {', '.join(_VALID_CLASSES)}"
            )

        # hard-stop is owner-only
        if cls == "hard-stop" and dec.get("decided_by") != owner:
            raise DecisionValidationError(
                f"decision[{i}]: hard-stop can only be set by the owner "
                f"(got decided_by={dec.get('decided_by')!r})"
            )


def _suggest_hard_stop(decisions: Sequence[Dict[str, Any]]) -> Optional[str]:
    """Return the first hard-stop keyword found in decision text, else None.

    This is a *suggestion* only -- it never sets the hard-stop flag.
    """
    for dec in decisions:
        text = (dec.get("text") or "").lower()
        for kw in _HARD_STOP_KEYWORDS:
            if kw in text:
                return kw
    return None


def suggest_hard_stop(decisions: Sequence[Dict[str, Any]]) -> Optional[str]:
    """Public wrapper: return the first hard-stop keyword found in decision text.

    This is a *suggestion* only -- it never sets the hard-stop flag.
    Callers can use this to display a hint without enforcing anything.
    """
    return _suggest_hard_stop(decisions)


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def _ensure_dir() -> None:
    os.makedirs(_DECISIONS_DIR, exist_ok=True)


def _path_for(list_id: str) -> str:
    return os.path.join(_DECISIONS_DIR, f"{list_id}.json")


def save_list(
    title: str,
    decisions: List[Dict[str, Any]],
    *,
    mode: str = "shadow",
    model: str = "cloud",
    owner: str = "owner",
    list_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a decision list.

    Validates the data, writes ``decisions/<list-id>.json``, then fires the
    ``decision-list-saved`` event to every registered handler.

    Returns the saved list payload (including the id).
    """
    _ensure_dir()

    if list_id is None:
        list_id = _new_list_id()

    payload = {
        "id": list_id,
        "title": title,
        "mode": mode,
        "model": model,
        "decisions": decisions,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }

    _validate_list(payload, owner)

    # Build the final record with validation hints
    record = dict(payload)
    record["suggest_hard_stop"] = _suggest_hard_stop(decisions)

    # Atomic write: write to a temp file then rename.
    path = _path_for(list_id)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, path)

    # Fire the save event.
    _fire_save_event(record)

    return record


def load_list(list_id: str) -> Dict[str, Any]:
    """Load a decision list by id.  Raises ``FileNotFoundError`` if missing."""
    path = _path_for(list_id)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"decision list not found: {list_id}")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def list_lists() -> List[Dict[str, Any]]:
    """Return a summary list of all stored decision lists."""
    _ensure_dir()
    out: List[Dict[str, Any]] = []
    for name in sorted(os.listdir(_DECISIONS_DIR)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(_DECISIONS_DIR, name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (json.JSONDecodeError, OSError):
            continue
        out.append({
            "id": data.get("id", name[:-5]),
            "title": data.get("title"),
            "mode": data.get("mode", "shadow"),
            "model": data.get("model", "cloud"),
            "decision_count": len(data.get("decisions", [])),
            "updated_at": data.get("updated_at"),
        })
    return out


# ---------------------------------------------------------------------------
# Event system
# ---------------------------------------------------------------------------

_Handler = Callable[[Dict[str, Any]], None]
_HANDLERS: Dict[str, _Handler] = {}


def register_handler(event_name: str, handler: _Handler) -> None:
    """Register *handler* for the given *event_name*.

    Handlers are identified by (event_name, handler) so the same handler can
    be registered for multiple events without duplication within one event.
    """
    _HANDLERS[f"{event_name}::{id(handler)}"] = handler


def unregister_handler(event_name: str, handler: _Handler) -> None:
    """Remove a previously registered *handler* for *event_name*."""
    key = f"{event_name}::{id(handler)}"
    _HANDLERS.pop(key, None)


def _fire_save_event(record: Dict[str, Any]) -> None:
    """Call every registered handler for ``decision-list-saved``."""
    event_name = "decision-list-saved"
    # Snapshot handlers so removal during iteration is safe.
    snapshot = list(_HANDLERS.items())
    for _key, handler in snapshot:
        try:
            handler(record)
        except Exception:
            # Don't let a misbehaving handler break the save.
            pass
