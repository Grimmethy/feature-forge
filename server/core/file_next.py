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

Critical features (owner 2026-12-26: 'These should just be built, they shouldn't be stopped arbitrarily'): an entry on the dashboard's critical list is fed
before the rest, in list order; a 'Milestone n: later' or 'out' label does not hold its items; and every ready unit is filed, one per tick, also while
another task of the entry is moving. Dependencies, a missing repo and an unmerged carry still hold a unit. The label itself is left as it is.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import checklist, filing, grill, manager_ledger, refusal_retry, status, store

OUTCOME = "file-next"
FINISHED_LABELS = ("done", "archived")


def _override(env) -> str:
    return (env.get("FEATUREFORGE_MANAGED_FEATURES") or env.get("OVERSEER_MANAGED_FEATURES") or "").strip()


def critical_slugs() -> list[str] | None:
    """The feature slugs on the dashboard's critical list, in list order; None when the list cannot be read (the caller records that). Never raises."""
    try:
        with filing._urlopen(urllib.request.Request(filing.AM_URL.rstrip("/") + "/api/critical"), timeout=5) as r:
            data = json.loads(r.read())
        rows = data["items"]
        return [i["id"] for i in rows if isinstance(i, dict) and i.get("type") == "feature" and isinstance(i.get("id"), str) and i["id"]]
    except Exception:
        return None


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


def built_by_merged_task(slug: str, item_id: str, root: Path | None = None) -> str | None:
    """The id of the merged task that built this item, or None (the owner check is _build_check)."""
    return _build_check(slug, item_id, root)[0]


def _build_check(slug: str, item_id: str, root: Path | None = None) -> tuple:
    """The id of a MERGED task in the feature's repo pipeline that already built this item, or None. A hand carry that built several items is filed under one
    item (or none), so another item it names would be filed again: owner 2026-12-15 (FF-3 of work-queue-order-file, built and merged by one carry with FF-2).
    A merged done record counts when its file name carries the item id as a word (carry titles name their items) and its text names the item id
    and the feature (its slug, or its title up to the first colon). Cheap: only file names are listed, only the few that carry the id are read. Never raises."""
    try:
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
        item = next((i for i in checklist.items(entries) if i["id"] == item_id), {"body": []})
        repo = filing.unit_repo(slug, item, None, root)
        pipeline = Path(filing.project_for(repo)["pipelineDir"])
        title = store.list_features(root)
        title = next((f["title"] for f in title if f["slug"] == slug), "")
        names = [p for p in (pipeline / "queue" / "done").glob("*.json") if re.search(rf"(?:^|-){re.escape(item_id.lower())}(?:-|$)", p.stem)]
    except Exception:
        return None, None
    phrase = title.split(":")[0].strip().lower()
    passed = []
    word = re.compile(rf"\b{re.escape(item_id)}\b", re.I)
    for p in names:
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or not rec.get("mergedAt"):
            continue
        ctx = rec.get("promptContext") if isinstance(rec.get("promptContext"), dict) else {}
        text = (str(rec.get("title") or "") + "\n" + str(ctx.get("rawText") or "")).lower()
        title_text = str(rec.get("title") or "").lower()
        fs = rec.get("featureSlug")
        if isinstance(fs, str) and fs:
            built = fs == slug
        else:
            built = bool(word.search(title_text) and ((phrase and phrase in title_text) or slug in title_text))
        if built:
            return str(rec.get("id") or p.stem), None
        if word.search(text) and ((phrase and phrase in text) or slug in text):
            passed.append((p.stem, fs if isinstance(fs, str) and fs else None))
    return None, (passed[0] if passed else None)


def _note_passed_over(slug: str, item_id: str, passed: tuple, root: Path | None) -> None:
    """Write one line to the feature's notes naming the merged task of ANOTHER feature that was passed over as this item's build
    (its file stem and featureSlug, or none). Written once per task: a line that already names it is left alone."""
    stem, fs = passed
    from . import manager                                  # manager imports this module, so the import is local
    p = manager._root(root) / slug / "notes.md"
    if p.exists() and f"{item_id}: passed over {stem} " in p.read_text(encoding="utf-8"):
        return
    manager._note(slug, item_id, f"passed over {stem} (featureSlug {fs or 'none'}): not a build of this feature; filed anyway", root, datetime.now(timezone.utc))


def next_unit(slug: str, root: Path | None = None, critical: bool = False, skip=frozenset()) -> dict | None:
    """The next fileable unit of one feature: {'item', 'piece' (label or None), 'key', 'title'}, or None when nothing can be filed now.
    Among the units whose dependencies are filed, the earliest open milestone comes first (checklist.milestone; held 'later'/'out' items stay held);
    file order breaks ties. critical=True: a held item is fileable too. skip: unit keys to pass over (already decided). Only this feature is reordered: the order across features (decide) is the owner's order file, unchanged."""
    try:
        if not grill.target_repo(slug, root)["name"]:
            return None                                  # filing needs a repo; the owner chooses it
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    except (store.StoreError, filing.FilingError):
        return None
    items = checklist.items(entries)
    by_id = {i["id"]: i for i in items}
    ready = []                                            # (milestone rank, file position, item, unit): every unit that could be filed now
    for pos, it in enumerate(items):
        if it["ticked"] or (checklist.is_held(it) and not critical):
            continue
        ps = checklist.pieces(it)
        if ps:
            unfiled = [p for p in ps if not p["ticked"] and not p["meta"].get("task") and f"{it['id']}/{p['id']}" not in skip]
            if not unfiled:
                continue
            unit = {"item": it["id"], "piece": unfiled[0]["id"], "key": f"{it['id']}/{unfiled[0]['id']}", "title": unfiled[0]["title"]}
        else:
            if checklist.is_locked(it):
                continue
            unit = {"item": it["id"], "piece": None, "key": it["id"], "title": it["title"]}
        if unit["key"] in skip:
            continue
        try:
            filing._item_dep_tasks(by_id, it["id"], it)   # raises while a dependency is not filed yet
        except filing.FilingError:
            continue
        if filing.open_foreign_prereqs(slug, by_id, it, unfiled[0] if ps else None, root):
            continue                                      # a prerequisite in another repo is not merged: the task would not wait for it, so hold the item
        ready.append((_milestone_rank(it), pos, it, unit))
    ready.sort(key=lambda r: (r[0], r[1]))                # earliest open milestone first inside this feature; file order breaks ties
    for _rank, _pos, it, unit in ready:
        if unit["piece"] is None:
            built, passed = _build_check(slug, it["id"], root)
            if passed:
                _note_passed_over(slug, it["id"], passed, root)
            if built:
                continue                                      # already built by a merged carry: never file it again; the owner or the check-off ticks it
        return unit
    return None


_LABEL_RE = re.compile(r"[\w.-]+")


def precondition(slug: str, root: Path | None = None) -> str | None:
    """The cheap check a unit needs before filing is tried: the feature has a target repo, its label is well formed, and the repo is registered.
    Returns a refusal reason code (refusal_retry.REASON_*) or None when filing may be tried. A registry that cannot be read counts as not registered."""
    try:
        name = grill.target_repo(slug, root)["name"]
    except Exception:
        return refusal_retry.REASON_REPO_NOT_REGISTERED
    if not name:
        return refusal_retry.REASON_REPO_NOT_REGISTERED
    if not isinstance(name, str) or not _LABEL_RE.fullmatch(name):
        return refusal_retry.REASON_REPO_LABEL
    try:
        filing.project_for(name)
    except filing.FilingError:
        return refusal_retry.REASON_REPO_NOT_REGISTERED
    return None


def next_unit_checked(slug: str, root: Path | None = None, critical: bool = False, skip=frozenset()) -> tuple[dict | None, str | None]:
    """next_unit with the refusal reason: (None, reason code) when the precondition refuses, else (next_unit(...), None).
    next_unit's own return values are unchanged; the precondition is the same check the refusal and the retry gate both use."""
    reason = precondition(slug, root)
    if reason is not None:
        return None, reason
    return next_unit(slug, root, critical, skip), None


def note_filed(slug: str, unit_key: str, root: Path | None = None) -> bool:
    """Remove this unit's stale 'OWNER: not filed automatically' line from the feature's notes.md. Every other line is kept byte-for-byte.
    Returns True when a line was removed; a missing notes.md is a no-op. Raises OSError when the file cannot be read or written."""
    from . import manager                                  # manager imports this module, so the import is local
    p = manager._root(root) / slug / "notes.md"
    if not p.exists():
        return False
    text = p.read_text(encoding="utf-8")
    new = refusal_retry.clear_owner_note(text, unit_key)
    if new == text:
        return False
    p.write_text(new, encoding="utf-8")
    return True


def _milestone_rank(item: dict) -> int:
    """Where an item sorts inside its feature: its milestone number; an item with no milestone (field or body line) sorts after every numbered one,
    because the code does not call it milestone 1 (checklist.milestone gives None and the checklist page lists it under 'No milestone')."""
    ms = checklist.milestone(item)
    return ms["n"] if ms else 10 ** 9


def _merged_task(tid: str, root: Path | None) -> bool:
    """True when a registered project's done/ folder holds this task with a mergedAt. Never raises."""
    try:
        projects = filing.all_projects()
    except Exception:
        return False
    for proj in projects:
        pdir = proj.get("pipelineDir") if isinstance(proj, dict) else None
        if not pdir:
            continue
        try:
            rec = json.loads((Path(pdir) / "queue" / "done" / f"{tid}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("mergedAt"):
            return True
    return False


def _unmerged_carry(c: dict, root: Path | None) -> str | None:
    """For an archived unit replaced by a carry (archive reason 'replaced by <id>'): the replacing task id that has not merged, or None.
    A replacing task that is in no done/ folder counts as unmerged, so the next item waits for its merge."""
    if c.get("label") != "archived" or not isinstance(c.get("record"), dict):
        return None
    try:
        ids = status.replaced_ids(c["record"], c.get("task") or "")
    except Exception:
        return None
    for tid in ids:
        if not _merged_task(tid, root):
            return tid
    return None


def _hold_row(slug: str, c: dict, carry: str, root: Path | None) -> None:
    """Write the 'filing held' event to the manager ledger for this feature. Never raises."""
    try:
        manager_ledger.append(slug, {"kind": "filing", "event": "held", "item": c.get("item"), "task": c.get("task"), "carry": carry,
                                     "text": f"filing held: waiting on carry {carry}"}, root)
    except Exception:
        pass


def _release_rows(slug: str, candidates: list[dict], root: Path | None) -> None:
    """Write the 'released' event for each carry that replaced an archived unit of this feature and has now merged, just before the
    next item is filed. Never raises."""
    for c in candidates:
        if c.get("slug") != slug or c.get("label") != "archived" or not isinstance(c.get("record"), dict):
            continue
        try:
            ids = status.replaced_ids(c["record"], c.get("task") or "")
        except Exception:
            continue
        for tid in ids:
            if _merged_task(tid, root):
                try:
                    manager_ledger.append(slug, {"kind": "filing", "event": "released", "item": c.get("item"), "task": c.get("task"), "carry": tid,
                                                 "text": f"released: carry {tid} merged"}, root)
                except Exception:
                    pass


def decide(candidates: list[dict], root: Path | None = None, env=None, seen=frozenset(), critical=()) -> dict | None:
    """The first managed feature that needs its next unit, as a manager decision {'outcome','slug','key','reason'}, or None.
    `candidates` is manager.candidates(): every filed, unticked unit with its queue label. `seen` holds the (slug, item, task, outcome) keys decided inside the dedup window:
    a unit already decided is skipped so the NEXT managed feature is considered (one stuck unit must never starve the others).
    `critical`: slugs on the critical list; they come first, are not held by a milestone label, and get every ready unit even while a task of theirs is moving."""
    critical = list(critical or ())
    moving, carried = set(), set()
    for c in candidates:
        if c.get("label") not in FINISHED_LABELS:
            moving.add(c["slug"])
        else:
            carry = _unmerged_carry(c, root)
            if carry:
                moving.add(c["slug"])
                carried.add(c["slug"])
                _hold_row(c["slug"], c, carry, root)
    try:
        known = {f["slug"] for f in store.list_features(root)}
    except store.StoreError:
        return None
    for slug in dict.fromkeys(critical + managed_slugs(env, root)):
        crit = slug in critical
        if slug not in known or slug in (carried if crit else moving):
            continue
        unit = next_unit(slug, root, True, {k for s, k, _t, o in seen if s == slug and o == OUTCOME}) if crit else next_unit(slug, root)
        if unit and (slug, unit["key"], "", OUTCOME) not in seen:
            _release_rows(slug, candidates, root)
            return {"outcome": OUTCOME, "slug": slug, "key": unit["key"], "reason": f"{'critical feature' if crit else 'nothing is in flight'}; next unfiled: {unit['key']} {unit['title'][:70]}"}
    return None
