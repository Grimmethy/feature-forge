"""Stall colours for the board: is each feature with open work moving, idle, or stuck? Standard library only.

Owner, 2026-12-06: "We need some sort of stall indicator on the feature Forge tab ... turning the bar yellow with a short explanation as to what
is stalled so that I can see these at a glance and immediately call it out." Grill decisions (request.md of the stall-colours entry):
  RED    a hard stall, shown at once: a piece in needs-clarification/ or blocked/; an applied piece whose branch is not merged (a record in done/
         with a branch and no mergedAt); the first piece held because prior-art.md says 'status: failed' while no piece has started.
  YELLOW open work and no piece of the feature changed state for an hour (every feature, low priority included: it says nobody worked on it).
  GREEN  only recent activity: a piece changed state within the hour, or a piece sits in drafting/ or review/ now.
A Done feature (or one with no open item) gets no stall. The line names the oldest stall: '<label> <reason> · <age>', with '+N more'.
Owner, 2026-12-06 (FF-2): green cards also say what merged last and when: stall['lastMerge'] = {label, title, at} of the feature's item or piece
whose task record in done/ has the newest mergedAt (ticked ones included), or None.

annotate(rows, root) adds row['stall'] to the rows of store.list_features. It reads every project's queue folders ONCE per call (file names only;
a record is read only when an open item names it), so the board stays cheap with ~200 features. No timer: it runs when the board asks.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from . import checklist, filing, store

IDLE_SECONDS = 3600                     # owner decision S1: an hour with no state change turns the bar yellow
LIVE_STATES = ("adhoc", "pending", "review", "approved", "blocked", "needs-clarification", "awaiting-confirm", "coordinating", "done")
HARD_STATES = {"needs-clarification": "waits on a question", "blocked": "is blocked"}
WORKING_STATES = ("drafting", "review")
_SEARCH_FAILED_RE = re.compile(r"^searched:.*\bstatus:\s*failed\b")
STARTED_STATES = ("drafting", "review", "approved", "blocked", "needs-clarification", "awaiting-confirm", "coordinating", "done")


def _when(text) -> float | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def age_text(seconds: float) -> str:
    """'45m', '20h', '3d': the age shown on the card."""
    s = max(0, int(seconds))
    if s < 3600:
        return "%dm" % (s // 60)
    if s < 86400 * 2:
        return "%dh" % (s // 3600)
    return "%dd" % (s // 86400)


def build_index(projects: list[dict]) -> dict[str, tuple[str, Path]]:
    """{task id: (queue state, record path)} over every registered project's queue folders: one directory listing per folder, no file read.
    A pipeline listed twice (an alias path) is read once. Drafting is one folder per lane."""
    index: dict[str, tuple[str, Path]] = {}
    seen: set[str] = set()
    for project in projects:
        pdir = project.get("pipelineDir")
        if not pdir:
            continue
        try:
            real = os.path.realpath(pdir)
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        q = Path(real) / "queue"
        for state in LIVE_STATES:
            try:
                names = os.listdir(q / state)
            except OSError:
                continue
            for name in names:
                if name.endswith(".json"):
                    index.setdefault(name[:-5], (state, q / state / name))
        try:
            lanes = os.listdir(q / "drafting")
        except OSError:
            lanes = []
        for lane in lanes:
            try:
                names = os.listdir(q / "drafting" / lane)
            except OSError:
                continue
            for name in names:
                if name.endswith(".json"):
                    index[name[:-5]] = ("drafting", q / "drafting" / lane / name)   # a drafting copy wins: that is where the lane works
    return index


def _read(path: Path) -> dict:
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return rec if isinstance(rec, dict) else {}


def _last_change(rec: dict) -> float | None:
    times = [_when(h.get("at")) for h in (rec.get("history") or []) if isinstance(h, dict)]
    times = [t for t in times if t is not None]
    return max(times) if times else _when(rec.get("createdAt"))


def _since(rec: dict, stage: str) -> float | None:
    """When the record last entered `stage` (its newest history row of that stage), else its last change."""
    for h in reversed(rec.get("history") or []):
        if isinstance(h, dict) and h.get("stage") == stage:
            t = _when(h.get("at"))
            if t is not None:
                return t
    return _last_change(rec)


def _short(text, n=70) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _question(rec: dict) -> str:
    nc = rec.get("needsClarification")
    if isinstance(nc, dict):
        return str(nc.get("openQuestions") or nc.get("question") or nc.get("reason") or "")
    return str(nc or "")


def _pieces_of(slug: str, root) -> tuple[list[dict], bool]:
    """(every unticked unit of a feature that names a task: [{'label', 'task'}], whether any item or piece is ticked already).
    An item with pieces gives its unticked pieces; one without, itself. A ticked item or piece means the feature has started."""
    try:
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    except (OSError, ValueError, store.StoreError):
        return [], False
    out = []
    started = False
    for item in checklist.items(entries):
        if item["ticked"]:
            started = True
            continue
        ps = checklist.pieces(item)
        started = started or any(p["ticked"] for p in ps)
        if ps:
            for p in ps:
                if not p["ticked"] and p["meta"].get("task"):
                    out.append({"label": "%s/%s" % (item["id"], p["id"]) if p["id"] else item["id"], "task": p["meta"]["task"]})
        elif item["meta"].get("task"):
            out.append({"label": item["id"], "task": item["meta"]["task"]})
    return out, started


def _refused(slug: str, root) -> list[tuple[str, str]]:
    """(item id, reason) of every open item the manager was refused when it tried to file it (checklist.set_refused)."""
    try:
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    except (OSError, ValueError, store.StoreError):
        return []
    return [(i["id"], i["meta"]["refused"]) for i in checklist.items(entries) if not i["ticked"] and i["meta"].get("refused")]


def _all_units(slug: str, root) -> list[dict]:
    """Every item and piece of a feature that names a task, ticked or not: [{'label', 'title', 'task'}] (for the last merge)."""
    try:
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    except (OSError, ValueError, store.StoreError):
        return []
    out = []
    for item in checklist.items(entries):
        if item["meta"].get("task"):
            out.append({"label": item["id"], "title": item["title"], "task": item["meta"]["task"]})
        for p in checklist.pieces(item):
            if p["meta"].get("task"):
                out.append({"label": "%s/%s" % (item["id"], p["id"]) if p["id"] else item["id"], "title": p["title"] or item["title"],
                            "task": p["meta"]["task"]})
    return out


def last_merge(slug: str, root, index: dict) -> dict | None:
    """{label, title, at} of the feature's newest merged task (mergedAt of its record in done/), or None. Reads only done/ records the
    checklist names, so the cost is one small file per merged item."""
    best = None
    for unit in _all_units(slug, root):
        found = index.get(unit["task"])
        if not found or found[0] != "done":
            continue
        at = _when(_read(found[1]).get("mergedAt"))
        if at is not None and (best is None or at > best["at"]):
            best = {"label": unit["label"], "title": _short(unit["title"], 80), "at": at}
    return best


def _search_failed(slug: str, root) -> bool:
    try:
        first = store.read_file(slug, "prior-art.md", root).split("\n", 1)[0]
    except (OSError, ValueError, store.StoreError):
        return False
    return bool(_SEARCH_FAILED_RE.match(first.strip()))


def feature_stall(slug: str, root, index: dict, now: float, repo: str = "", open_items: int = 0) -> dict:
    """{colour, line, more, piece, since, detail} for one feature with open work. `detail` is the stuck piece's question or block reason."""
    units = []
    found_units, started = _pieces_of(slug, root)
    for unit in found_units:
        found = index.get(unit["task"])
        if not found:
            continue
        state, path = found
        rec = _read(path)
        units.append(dict(unit, state=state, rec=rec))
        if state == "coordinating":                     # a hub: its pieces are separate records; a stuck hub piece is this unit's stall
            for sub in rec.get("subTasks") or []:
                sid = sub.get("id") if isinstance(sub, dict) else None
                hit = index.get(sid or "")
                if hit and hit[0] != "done":
                    short = "-".join(sid.split("-")[:2]) if sid.startswith("HUB") else sid[:24]
                    units.append({"label": "%s %s" % (unit["label"], short), "task": sid, "state": hit[0], "rec": _read(hit[1])})
    red = []
    for u in units:
        rec, state = u["rec"], u["state"]
        if state in HARD_STATES:
            detail = _question(rec) if state == "needs-clarification" else str(rec.get("blockedReason") or "")
            red.append({"piece": u["label"], "reason": HARD_STATES[state], "since": _since(rec, state), "detail": detail})
        elif state == "done" and rec.get("branch") and not rec.get("mergedAt"):
            red.append({"piece": u["label"], "reason": "applied, not merged", "since": _last_change(rec),
                        "detail": "branch %s has no merge" % rec.get("branch")})
    for item_id, why in _refused(slug, root):
        red.append({"piece": item_id, "reason": "not filed: %s" % _short(why, 90), "since": None, "detail": why})
    if _search_failed(slug, root) and not started and not any(u["state"] in STARTED_STATES for u in units):
        red.append({"piece": "first piece", "reason": "held: prior-art search failed", "since": None, "detail": "prior-art.md says status: failed"})
    if red:
        red.sort(key=lambda r: (r["since"] is None, r["since"] or 0))
        top = red[0]
        age = (" · " + age_text(now - top["since"])) if top["since"] else ""
        return {"colour": "red", "line": "%s %s%s" % (top["piece"], top["reason"], age), "more": len(red) - 1, "piece": top["piece"],
                "since": top["since"], "detail": _short(top["detail"], 600)}
    changes = [c for c in (_last_change(u["rec"]) for u in units) if c is not None]
    newest = max(changes) if changes else None
    if any(u["state"] in WORKING_STATES for u in units) or (newest is not None and now - newest < IDLE_SECONDS):
        return {"colour": "green", "line": "", "more": 0, "piece": "", "since": newest, "detail": ""}
    waiting = [u for u in units if u["state"] in ("adhoc", "pending", "approved", "awaiting-confirm", "coordinating")]
    words = {"adhoc": "not claimed", "pending": "waiting for a lane", "approved": "approved, not applied",
             "awaiting-confirm": "waits for a confirm", "coordinating": "hub waiting"}
    if waiting:
        oldest = min(waiting, key=lambda u: _last_change(u["rec"]) or now)
        since = _last_change(oldest["rec"])
        line = "%s %s%s" % (oldest["label"], words[oldest["state"]], (" · " + age_text(now - since)) if since else "")
        return {"colour": "yellow", "line": line, "more": len(waiting) - 1, "piece": oldest["label"], "since": since, "detail": ""}
    if newest:
        line = "no change · " + age_text(now - newest)
    elif open_items > 0 and not repo:
        line = "no repo chosen"
    else:
        line = "nothing filed yet"
    return {"colour": "yellow", "line": line, "more": 0, "piece": "", "since": newest, "detail": ""}


def annotate(rows: list[dict], root=None, now: float | None = None, projects: list[dict] | None = None) -> list[dict]:
    """Add row['stall'] (or None) to each row of store.list_features. One queue index per call."""
    now = time.time() if now is None else now
    if projects is None:
        try:
            projects = filing.all_projects()
        except filing.FilingError:
            projects = []
    index = build_index(projects)
    for row in rows:
        if row.get("status") == "Done" or not row.get("total") or row.get("ticked", 0) >= row.get("total", 0):
            row["stall"] = None
            continue
        try:
            row["stall"] = feature_stall(row["slug"], root, index, now)
            # Only a green card shows the last merge (FF-2), so only a green card pays for reading its done records.
            row["stall"]["lastMerge"] = last_merge(row["slug"], root, index) if row["stall"]["colour"] == "green" else None
        except Exception as e:  # noqa: BLE001 - one unreadable feature must not break the board
            row["stall"] = {"colour": "yellow", "line": "stall state unreadable: %s" % _short(e, 80), "more": 0, "piece": "", "since": None, "detail": ""}
    return rows
