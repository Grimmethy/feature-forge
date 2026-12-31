"""A Done feature leaves the priority order; a Done feature that gets new work comes back at the bottom. Standard library only.

Owner 2026-12-08: "Done tasks should have their priority stripped on completion, then everything still in queue should move up one to fill the
space." This reverses decision Q5 of #31 (a Done feature used to keep its slot in order.json).

Event driven, no timer, no loop. The caller (server/app.py) takes `snapshot()` before a request that can change checklist ticks and calls
`reconcile()` after it; the once-per-start sync does the same around status.sync_all. Done is derived from the checklist (store.derive_status), so
this compares the status before and after:
  * Done now and still named in order.json -> store.remove_from_order, then ranks are pushed to the dashboard (/api/feature-rank) the way a reorder
    does (rank_push.push);
  * Done before and not Done now (item added, re-opened, re-filed) -> store.append_to_order (bottom, no duplicate, only when an order exists), then
    the same push.
Nothing is pushed when nothing changed. A failed push is recorded by rank_push (.rank-sync.json, shown as "Rank not synced" with Retry now) and is
redone by the next reorder push; it never undoes the order change.

cleanup() is the one-time pass: remove every Done slug still in order.json, close the gaps, push once, log what was removed. dry_run=True first.
"""
from __future__ import annotations

from pathlib import Path

from . import rank_push, store


def snapshot(root: Path | None, slug: str | None = None) -> dict[str, str]:
    """{slug: status} for every feature, or only for `slug` when it names a feature."""
    rows = {r["slug"]: r["status"] for r in store.list_features(root)}
    if slug is not None and slug in rows:
        return {slug: rows[slug]}
    return rows


def reconcile(root: Path | None, before: dict[str, str], push=None) -> dict:
    """Compare `before` (a snapshot) with the statuses now and fix order.json. Returns {removed, added, pushed}.
    `push` is the ranks push (default rank_push.push; a test passes a recorder)."""
    push = push or rank_push.push
    after = snapshot(root)
    removed, added = [], []
    for slug in before:
        now = after.get(slug)
        if now is None:
            continue
        if now == "Done":
            if before[slug] != "Done":
                store.record_completed(root, slug)      # the moment it turned Done
            if store.remove_from_order(root, slug):
                removed.append(slug)
        elif before[slug] == "Done":
            store.clear_completed(root, slug)           # re-opened: the next completion is stamped afresh
            if store.append_to_order(root, slug):
                added.append(slug)
    pushed = bool(removed or added)
    if pushed:
        push(root)
    return {"removed": removed, "added": added, "pushed": pushed}


def cleanup(root: Path | None, dry_run: bool = True, push=None) -> dict:
    """One-time cleanup of the Done slugs still named in order.json. dry_run changes nothing and pushes nothing. Applied: every Done slug is
    removed in ONE atomic write (the gaps close because order.json is a plain list) and the ranks are pushed once. A slug that is not a feature
    is left alone. Returns {removed (old order), kept (length of the order after), pushed, dry_run}."""
    push = push or rank_push.push
    status = {r["slug"]: r["status"] for r in store.list_features(root)}
    order = store.read_order(root)
    gone = [s for s in order if status.get(s) == "Done"]
    res = {"removed": gone, "kept": len(order) - len(gone), "pushed": False, "dry_run": dry_run}
    if dry_run or not gone:
        return res
    drop = set(gone)
    store.write_order(root, [s for s in order if s not in drop])
    push(root)
    res["pushed"] = True
    return res
