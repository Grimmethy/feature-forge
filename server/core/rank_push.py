"""Send the owner's feature order to Agent Manager: POST {slug: rank} to the dashboard's /api/feature-rank. Standard library only.

The map is store.placed_ranks(): the features the owner placed in the saved order that are not Done, 1 = top (a feature nobody placed is not sent, so
it stays unranked in the pipeline). Agent Manager replaces its whole map with it and the lanes read it at
claim time, so a task needs only its featureSlug (filing.py stamps it). The result of the last push is kept in <features root>/.rank-sync.json:
{synced, at, count, error}. A push that fails is recorded there and never raises: saving an order must not depend on the dashboard being up.

It is a function for an event: the caller is the reorder route (the order was saved), a retry click, or the server start. No timer, no loop.
Not sent: an empty map (no feature is placed yet; Agent Manager refuses an empty map), recorded as synced false with that reason.
"""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import filing, store

STATE_FILE = ".rank-sync.json"
ROUTE = "/api/feature-rank"


def _root(root: Path | None) -> Path:
    return Path(root) if root is not None else store.DEFAULT_ROOT


def state(root: Path | None = None) -> dict:
    """The last push: {synced, at, count, error}. No file, or one that cannot be read: never pushed."""
    try:
        data = json.loads((_root(root) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("synced"), bool):
        return {"synced": False, "at": None, "count": 0, "error": "never pushed"}
    return {"synced": data["synced"], "at": data.get("at"), "count": data.get("count") or 0, "error": data.get("error")}


def _save(root: Path | None, row: dict) -> dict:
    base = _root(root)
    base.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=base, prefix=".rank-sync-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(row))
        os.replace(tmp, base / STATE_FILE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return row


def push(root: Path | None = None, now: datetime | None = None) -> dict:
    """Send the current ranks once and record the result. Returns the recorded state; never raises for a refused or failed push."""
    at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ranks = store.placed_ranks(root)
    if not ranks:
        return _save(root, {"synced": False, "at": at, "count": 0, "error": "nothing to send: no feature has been placed in the order"})
    try:
        filing._post(ROUTE, ranks)
    except filing.FilingError as e:
        return _save(root, {"synced": False, "at": at, "count": len(ranks), "error": str(e)[:300]})
    return _save(root, {"synced": True, "at": at, "count": len(ranks), "error": None})
