"""file-next: keep a managed feature fed. Decides which unfiled checklist unit the manager files next, so the pipeline never runs dry of managed work.

Owner 2026-12-05: 'If we don't have the system file automatically it suddenly isn't an automatic system.' Filing was only ever a button (filing.file_item); nothing
called it for the next piece, so 160 pieces of managed features sat unfiled while the lanes took brain-dump tasks. This module is the missing trigger. It is pure
decision code: manager.py runs it from tick() (an event wake-up, never a timer) and acts through filing.file_item.

Rule: every entry in scope is fed, in the owner's saved order (features/order.json, the same file the server reads through store.read_order, so the order
the owner sees is the order the filer follows). Per entry: when it has NO filed, unticked task that is still moving (every filed unit is done or archived, or
none is filed yet), the next unit is the first unfiled item (or, for an item with pieces, its first unfiled piece) whose dependencies are all filed. An entry
with no checklist items (a placeholder) gets nothing. One unit per decision, one decision per tick; a unit waits for what it depends on. A missing or
unreadable order.json feeds nothing and order_problem() says why (manager.tick records it). Tests may point FEATUREFORGE_MANAGED_FEATURES (or
OVERSEER_MANAGED_FEATURES) at a plain slug list instead.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import checklist, filing, grill, store

OUTCOME = "file-next"
FINISHED_LABELS = ("done", "archived")


def _override(env) -> str:
    return (env.get("FEATUREFORGE_MANAGED_FEATURES") or env.get("OVERSEER_MANAGED_FEATURES") or "").strip()


def order_problem(root: Path | None = None, env=None) -> str | None:
    """Why the saved order cannot feed anything (missing, unreadable, not a list, empty), or None when it is usable. Never raises.
    An env override list (tests) has no order.json to complain about."""
    env = os.environ if env is None else env
    if _override(env):
        return None
    path = (Path(root) if root is not None else store.DEFAULT_ROOT) / store.ORDER_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return f"{path} is missing: nothing is fed"
    except (OSError, ValueError) as e:
        return f"{path} is unreadable ({type(e).__name__}): nothing is fed"
    if not isinstance(data, list):
        return f"{path} is not a list of slugs: nothing is fed"
    if not any(isinstance(x, str) and x for x in data):
        return f"{path} names no entries: nothing is fed"
    return None


def managed_slugs(env=None, root: Path | None = None) -> list[str]:
    """The slugs to feed, in order: features/order.json (store.read_order, the file the server uses), or the env override list when one is set
    (tests). A missing or unreadable file means none (see order_problem). Never raises."""
    env = os.environ if env is None else env
    over = _override(env)
    if over:
        try:
            text = Path(os.path.expanduser(over)).read_text(encoding="utf-8")
        except OSError:
            return []
        return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    try:
        return store.read_order(root)
    except Exception:
        return []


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
        if it["ticked"] or checklist.is_held(it):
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
    for slug in managed_slugs(env, root):
        if slug not in known or slug in moving:
            continue
        unit = next_unit(slug, root)
        if unit and (slug, unit["key"], "", OUTCOME) not in seen:
            return {"outcome": OUTCOME, "slug": slug, "key": unit["key"], "reason": f"nothing is in flight; next unfiled: {unit['key']} {unit['title'][:70]}"}
    return None
