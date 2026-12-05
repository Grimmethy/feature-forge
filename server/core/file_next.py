"""file-next: keep a managed feature fed. Decides which unfiled checklist unit the manager files next, so the pipeline never runs dry of managed work.

Owner 2026-12-05: 'If we don't have the system file automatically it suddenly isn't an automatic system.' Filing was only ever a button (filing.file_item); nothing
called it for the next piece, so 160 pieces of managed features sat unfiled while the lanes took brain-dump tasks. This module is the missing trigger. It is pure
decision code: manager.py runs it from tick() (an event wake-up, never a timer) and acts through filing.file_item.

Rule, per managed feature (the list the overseer reads: FEATUREFORGE_MANAGED_FEATURES, else OVERSEER_MANAGED_FEATURES, else
~/.config/feature-manager/managed-features.txt): when the feature has NO filed, unticked task that is still moving (every filed unit is done or archived, or none is
filed yet), the next unit is the first unfiled item (or, for an item with pieces, its first unfiled piece) whose dependencies are all filed. One unit per decision.
There is no cap: the load follows the managed features, at most one next unit each, and a unit waits for what it depends on.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import checklist, filing, grill, store

OUTCOME = "file-next"
DEFAULT_MANAGED_FILE = "~/.config/feature-manager/managed-features.txt"
FINISHED_LABELS = ("done", "archived")


def managed_slugs(env=None) -> list[str]:
    """The managed feature slugs, in file order. A missing or unreadable file means none are managed (nothing is fed). Never raises."""
    env = os.environ if env is None else env
    path = (env.get("FEATUREFORGE_MANAGED_FEATURES") or env.get("OVERSEER_MANAGED_FEATURES") or DEFAULT_MANAGED_FILE).strip()
    try:
        text = Path(os.path.expanduser(path)).read_text(encoding="utf-8")
    except OSError:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def next_unit(slug: str, root: Path | None = None) -> dict | None:
    """The next fileable unit of one feature: {'item', 'piece' (label or None), 'key', 'title'}, or None when nothing can be filed now."""
    try:
        if not grill.target_repo(slug, root)["name"]:
            return None                                  # filing needs a repo; the owner chooses it
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    except (store.StoreError, filing.FilingError):
        return None
    items = checklist.items(entries)
    by_id = {i["id"]: i for i in items}
    for it in items:
        if it["ticked"]:
            continue
        ps = checklist.pieces(it)
        if ps:
            unfiled = [p for p in ps if not p["ticked"] and not p["meta"].get("task")]
            if not unfiled:
                continue
            unit = {"item": it["id"], "piece": unfiled[0]["id"], "key": f"{it['id']}/{unfiled[0]['id']}", "title": unfiled[0]["title"]}
        else:
            if checklist.is_locked(it):
                continue
            unit = {"item": it["id"], "piece": None, "key": it["id"], "title": it["title"]}
        try:
            filing._item_dep_tasks(by_id, it["id"], it)   # raises while a dependency is not filed yet
        except filing.FilingError:
            continue
        return unit
    return None


def decide(candidates: list[dict], root: Path | None = None, env=None, seen=frozenset()) -> dict | None:
    """The first managed feature that needs its next unit, as a manager decision {'outcome','slug','key','reason'}, or None.
    `candidates` is manager.candidates(): every filed, unticked unit with its queue label. `seen` holds the (slug, item, task, outcome) keys decided inside the dedup window:
    a unit already decided is skipped so the NEXT managed feature is considered (one stuck unit must never starve the others)."""
    moving = {c["slug"] for c in candidates if c.get("label") not in FINISHED_LABELS}
    try:
        known = {f["slug"] for f in store.list_features(root)}
    except store.StoreError:
        return None
    for slug in managed_slugs(env):
        if slug not in known or slug in moving:
            continue
        unit = next_unit(slug, root)
        if unit and (slug, unit["key"], "", OUTCOME) not in seen:
            return {"outcome": OUTCOME, "slug": slug, "key": unit["key"], "reason": f"nothing is in flight; next unfiled: {unit['key']} {unit['title'][:70]}"}
    return None
