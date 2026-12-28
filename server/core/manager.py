"""The feature manager's decisions: keep filed feature tasks from being forgotten or lost. Standard library only.

It is a WATCHER. For each filed, unticked task (an item's own task, or a sub-piece's task, keyed 'FF-4/4c') it looks at where the Agent Manager task stands and picks one outcome from a
closed list; it never carries, verifies, merges, discards or archives anything (those loops already exist elsewhere):
  ok           the task is moving: nothing to do
  tick         the task merged: tick the item (status.sync)
  bump         the task sits unclaimed (adhoc or pending) past UNCLAIMED_MIN minutes: set premium once ('bumped:' stamp, never twice;
               for a piece only that piece's task is raised and only its line is stamped)
  refile       the task vanished from every queue folder: file the item (or just that piece) again
  flag         anything else that needs an owner's eye (blocked, needs clarification, done but never merged, archived, overdue):
               one line in features/<slug>/notes.md
  link         a stalled task for which the stalled-task worker filed a system fix (its ledger row ESCALATE-MECHANISM names the fix task):
               the dependency 'this piece waits on fix Y' is recorded in features/<slug>/manager.jsonl (a friction row and a LINK decision row)
  track-fix    the same, on a later wake while the fix is not merged: one more hit on that friction; at 3 hits the FIX task is set premium
  ask-owner    a step only the owner can do (a confirmation that waits; a task that vanished again after it was already filed again):
               a gate row in manager.jsonl with the evidence and the exact click, mirrored as one line in notes.md
The list is closed (OUTCOMES): an outcome outside it is written to the ledger as an error and nothing is done. The manager files NO fix tasks
(owner 2026-11-30: the stalled-task worker files fixes, the manager tracks them); it does file the next piece of a managed feature (file-next, owner 2026-12-05). What _act can do is ACTIONS, and nothing else: it has no code
path that edits code, merges, discards, archives, deletes a branch, pushes, restarts, records a verdict or answers a grill-bot question.
One item per tick. Modes: off, dry-run (the default: only the ledger says what it would do) and on. Every decision is written to
<features root>/.manager-ledger.jsonl BEFORE it is acted on; the same decision for the same task is not repeated within 24 hours, so
a stuck item cannot spin it. A marker file <features root>/.manager-disabled turns it off. Deadlines are proposed only once at least
10 merged items have timing rows (twice the median minutes). Nothing here polls: tick() is called by an event wake-up.

Per-outcome mode resolution (see effective_mode()): each outcome may be overridden by FEATUREFORGE_MANAGER_<OUTCOME> (outcome uppercased,
hyphens -> underscores). Defaults: bump -> dry-run (everything else follows FEATUREFORGE_MANAGER_MODE). Resolution order: per-outcome env
var wins; else per-outcome default; else global mode. Global 'off' forces all outcomes to 'off'. Per-outcome may only reduce activity vs.
the global mode (severity: off < dry-run < on). The --tick JSON output carries a 'modes' field: a dict mapping every OUTCOME to its
effective mode under the current env, so operators can see what would happen without acting.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import checkoff, checklist, file_next, filing, grill, manager_ledger, resolve_task, status, store

UNCLAIMED_MIN = 30
STALLED_MIN = 120
MIN_SAMPLES = 10
DEDUP_HOURS = 24
UNCLAIMED = ("adhoc", "pending")
MOVING = ("drafting", "review", "approved", "coordinating")
STALLED = ("blocked", "needs-clarification", "awaiting-confirm")
OUTCOMES = ("ok", "tick", "bump", "refile", "flag", "link", "track-fix", "ask-owner", "file-next")
# Everything _act may do, by name. tests/test_manager.py asserts this list against the calls _act really makes.
ACTIONS = ("status.sync", "filing.set_flag", "filing._post premium-priority", "filing.file_item", "store.write_file",
           "manager_ledger.append", "manager_ledger.add_hit", "notes.md line")
STALLED_LEDGER_ENV = "FEATUREFORGE_STALLED_LEDGER"
STALLED_LEDGER_DEFAULT = "~/.local/state/pipeline-ops/stalled-ledger.jsonl"

# Per-outcome defaults: bump runs dry-run unless the operator opts in; every other
# known outcome falls back to the global mode (see effective_mode). Values are
# normalised by effective_mode() against the global mode and the severity ordering
# below, so any string here is clamped on the way out.
_PER_OUTCOME_DEFAULTS: dict[str, str] = {"bump": "dry-run", "file-next": "dry-run"}

_MODE_SEVERITY = ("off", "dry-run", "on")


def mode() -> str:
    m = os.environ.get("FEATUREFORGE_MANAGER_MODE", "dry-run").strip().lower()
    return m if m in ("off", "dry-run", "on") else "dry-run"


def _global_mode(env: dict | os._Environ) -> str:
    """The global mode read from FEATUREFORGE_MANAGER_MODE (or env[...])."""
    m = env.get("FEATUREFORGE_MANAGER_MODE", "dry-run")
    if isinstance(m, str):
        m = m.strip().lower()
    return m if m in ("off", "dry-run", "on") else "dry-run"


def effective_mode(outcome: str, env: dict | os._Environ | None = None) -> str:
    """Resolve the mode to run one outcome under.

    Resolution order (per checklist.md:5):
      1. Per-outcome override: FEATUREFORGE_MANAGER_<OUTCOME> (outcome uppercased,
         hyphens -> underscores). If set, use it.
      2. Per-outcome default: _PER_OUTCOME_DEFAULTS[outcome] if present, else the
         global mode (FEATUREFORGE_MANAGER_MODE).
      3. Global-off clamp: if the global mode is 'off', the result is forced to
         'off' regardless of the per-outcome setting.
      4. Reduction clamp: the resolved mode cannot exceed the global mode in
         activity. Severity ordering is off < dry-run < on.
    """
    if env is None:
        env = os.environ
    global_m = _global_mode(env)
    key = "FEATUREFORGE_MANAGER_" + outcome.upper().replace("-", "_")
    raw = env.get(key)
    if isinstance(raw, str) and raw.strip():
        candidate = raw.strip().lower()
        candidate = candidate if candidate in ("off", "dry-run", "on") else "dry-run"
    else:
        default = _PER_OUTCOME_DEFAULTS.get(outcome)
        candidate = default if default else global_m
    # Global off overrides everything.
    if global_m == "off":
        return "off"
    # Per-outcome can only reduce activity vs. the global mode.
    global_sev = _MODE_SEVERITY.index(global_m) if global_m in _MODE_SEVERITY else 1
    candidate_sev = _MODE_SEVERITY.index(candidate) if candidate in _MODE_SEVERITY else 1
    return _MODE_SEVERITY[min(global_sev, candidate_sev)]


def _root(root: Path | None) -> Path:
    return Path(root) if root is not None else store.DEFAULT_ROOT


def deadline_minutes(root: Path | None = None) -> int | None:
    """Twice the median minutes of merged items, once there are MIN_SAMPLES rows; None before that."""
    log = _root(root) / ".timing.jsonl"
    try:
        rows = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return None
    minutes = [r["minutes"] for r in rows if isinstance(r.get("minutes"), (int, float))]
    return round(2 * statistics.median(minutes)) if len(minutes) >= MIN_SAMPLES else None


def decide(label: str | None, record: dict | None, age_min: float | None, item_meta: dict, deadline: int | None, facts: dict | None = None) -> dict:
    """The outcome for one item: {'outcome', 'reason'} (plus 'evidence' and 'click' for the newer outcomes). Pure: no I/O.
    `facts` is gather_facts(); without it the decision is the one of before."""
    f = facts or {}
    if f.get("carried") and label != "done":
        return {"outcome": "ok", "reason": "being carried by hand"}
    if label is None:
        if f.get("refiled"):
            return {"outcome": "ask-owner", "reason": "the task vanished again after it was filed again once",
                    "evidence": {"refiled": f["refiled"]}, "click": "look for the task by its id in the Agent Manager dashboard; if it is gone, press File on this piece in Feature Forge"}
        return {"outcome": "refile", "reason": "the task is in no queue folder"}
    if label in STALLED and f.get("fix"):
        fix = f["fix"]
        if f.get("fixMerged"):
            return {"outcome": "ok", "reason": f"its fix {fix} is merged: the stalled-task worker requeues it"}
        if not f.get("linked"):
            return {"outcome": "link", "reason": f"{label}: waits on the system fix {fix}", "evidence": {"fix": fix, "fixProject": f.get("fixProject")}}
        return {"outcome": "track-fix", "reason": f"{label}: still waits on the system fix {fix}", "evidence": {"fix": fix, "fixProject": f.get("fixProject")}}
    if label == "awaiting-confirm" and facts is not None and age_min is not None and age_min > STALLED_MIN:
        return {"outcome": "ask-owner", "reason": f"awaiting-confirm for {round(age_min)} minutes", "evidence": {"label": label, "minutes": round(age_min)},
                "click": "open the task in the Agent Manager dashboard and confirm or reject it"}
    if label == "done":
        if (record or {}).get("mergedAt"):
            return {"outcome": "tick", "reason": "the task merged"}
        return {"outcome": "flag", "reason": "the task is done but has no merge time (finished without a merge)"}
    if label == "archived":
        if f.get("replacedTicked"):
            return {"outcome": "tick", "reason": "replaced by merged work: " + (f.get("replacedReason") or "its replacement merged")}
        return {"outcome": "flag", "reason": "the task was archived"}
    if label in UNCLAIMED and age_min is not None and age_min > UNCLAIMED_MIN and item_meta.get("premium") != "true" and not item_meta.get("bumped"):
        return {"outcome": "bump", "reason": f"unclaimed for {round(age_min)} minutes"}
    if label in STALLED and age_min is not None and age_min > STALLED_MIN:
        return {"outcome": "flag", "reason": f"{label} for {round(age_min)} minutes"}
    if deadline is not None and age_min is not None and age_min > deadline:
        return {"outcome": "flag", "reason": f"past the {deadline}-minute deadline (twice the median of merged items), now {label}"}
    return {"outcome": "ok", "reason": label}


def _ledger(root: Path | None) -> Path:
    return _root(root) / ".manager-ledger.jsonl"


def _fingerprints(root: Path | None) -> set[str]:
    """The fp of every flag and bump row on record, read once per drain. A ledger file that does not exist yet is an empty set; an unreadable one raises."""
    p = _ledger(root)
    return manager_ledger.load_fingerprints(p) if p.exists() else set()


ROUND_STAGES = ("draft-attempt", "requeued", "blocked", "needs-clarification")


def _rounds(record: dict | None) -> int:
    """How often the task record was sent back or stopped: its history entries in ROUND_STAGES (0 without a record)."""
    return sum(1 for h in ((record or {}).get("history") or []) if isinstance(h, dict) and h.get("stage") in ROUND_STAGES)


def _recent(root: Path | None, now: datetime) -> set:
    seen = set()
    try:
        lines = _ledger(root).read_text(encoding="utf-8").splitlines()
    except OSError:
        return seen
    cutoff = now - timedelta(hours=DEDUP_HOURS)
    for line in lines:
        try:
            r = json.loads(line)
            if not isinstance(r, dict):
                continue
            if r.get("kind") == "intent" and datetime.fromisoformat(r["at"]) > cutoff:
                seen.add((r["slug"], r["item"], r["task"], r["outcome"]))
        except (ValueError, KeyError, TypeError):
            continue  # one corrupt line must not hide the intents after it
    return seen


def _append(root: Path | None, row: dict) -> None:
    _root(root).mkdir(parents=True, exist_ok=True)
    with _ledger(root).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def _keep_refusal(slug: str, item_id: str, reason: str, root: Path | None) -> None:
    """Keep the reason an item could not be filed on the item itself; filing it removes the mark (filing.file_item).
    The meta comment reads a word ending in ':' as a key and ends at '-->', so both are taken out of the reason."""
    entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    it = next((i for i in checklist.items(entries) if i["id"] == item_id), None)
    if it is None:
        return
    it["meta"]["refused"] = re.sub(r":(?=\s|$)", ",", " ".join(reason.split()).replace("--", "-"))
    it["dirty"] = True
    store.write_file(slug, "checklist.md", checklist.render(entries), root)


def _note(slug: str, item_id: str, text: str, root: Path | None, now: datetime) -> None:
    p = _root(root) / slug / "notes.md"
    head = "" if p.exists() else "# Manager notes\n\n"
    with p.open("a", encoding="utf-8") as f:
        f.write(f"{head}- {now.strftime('%Y-%m-%dT%H:%M:%SZ')} {item_id}: {text}\n")


def fix_for(task_id: str, ledger: Path | None = None) -> dict | None:
    """{'fix': task id, 'project': label} of the system fix the stalled-task worker filed for this task (its newest ESCALATE-MECHANISM result row
    with a filedTaskId), else None. Reads the worker's ledger; a missing or unreadable file is None."""
    p = Path(ledger) if ledger is not None else Path(os.environ.get(STALLED_LEDGER_ENV) or STALLED_LEDGER_DEFAULT).expanduser()
    found = None
    try:
        with p.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if task_id not in line or "ESCALATE-MECHANISM" not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("taskId") == task_id and r.get("outcome") == "ESCALATE-MECHANISM" and r.get("phase") == "result" \
                        and isinstance(r.get("filedTaskId"), str) and r["filedTaskId"]:
                    found = {"fix": r["filedTaskId"], "project": r.get("project") if isinstance(r.get("project"), str) else None}
    except OSError:
        return None
    return found


def _fix_merged(fix: dict) -> bool:
    try:
        label, rec = status.find_task(filing.project_for(fix["project"])["pipelineDir"], fix["fix"])
    except (filing.FilingError, TypeError, KeyError):
        return False
    return label == "done" and bool((rec or {}).get("mergedAt"))


def gather_facts(slug: str, key: str, task: str, label: str | None, root: Path | None = None, replaced_index: dict | None = None) -> dict:
    """The facts decide() needs beyond the queue label: the system fix this task waits on (only looked up for a stalled task), whether that fix
    merged, whether the dependency is already recorded, and how often this piece was filed again. All I/O of a decision is here."""
    rows = manager_ledger.rows(slug, root)
    facts = {"fix": None, "fixProject": None, "fixMerged": False, "linked": False,
             "refiled": sum(1 for r in rows if r["kind"] == "decision" and r.get("outcome") == "REFILE" and (r.get("evidence") or {}).get("key") == key)}
    if label in STALLED:
        fix = fix_for(task)
        if fix:
            facts.update(fix=fix["fix"], fixProject=fix["project"], fixMerged=_fix_merged(fix),
                         linked=any(r["kind"] == "decision" and r.get("outcome") == "LINK" and (r.get("evidence") or {}).get("key") == key
                                    and (r.get("evidence") or {}).get("fix") == fix["fix"] for r in rows))
    if label == "archived":
        dry = status.sync(slug, root, dry_run=True, replaced_index=replaced_index)   # the same pass the write uses; nothing is written here
        facts["replacedTicked"] = key in dry.get("ticked", [])
        facts["replacedReason"] = (dry.get("states", {}).get(key) or {}).get("reason")
    return facts


def _act(outcome: str, slug: str, key: str, reason: str, root: Path | None, now: datetime, decision: dict | None = None, replaced_index: dict | None = None) -> str:
    """Do one decision. `key` is an item id ('FF-4') or a piece ('FF-4/4c'). Everything it can do is listed in ACTIONS."""
    item_id, _, piece_id = key.partition("/")
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    d = decision or {}
    ev = d.get("evidence") or {}
    if outcome == "link":
        if not any(x["id"] == ev["fix"] for x in manager_ledger.friction_state(slug, root)):
            manager_ledger.append(slug, {"kind": "friction", "id": ev["fix"], "waitsOn": ev["fix"], "state": "open"}, root)
        manager_ledger.append(slug, {"kind": "decision", "outcome": "LINK", "evidence": {"key": key, "fix": ev["fix"], "fixProject": ev.get("fixProject")}}, root)
        return f"recorded: waits on {ev['fix']}"
    if outcome == "track-fix":
        hits = manager_ledger.add_hit(slug, ev["fix"], root)
        if manager_ledger.premium_due(slug, ev["fix"], root) and hits == manager_ledger.PREMIUM_HITS and ev.get("fixProject"):
            project = filing.project_for(ev["fixProject"])
            filing._post(f"/api/task-anywhere/{ev['fix']}/premium-priority?project={project['repoRoot']}", {"enabled": True, "by": "operator-ui"})
            return f"hit {hits}: the fix {ev['fix']} set premium"
        return f"hit {hits} on {ev['fix']}"
    if outcome == "ask-owner":
        manager_ledger.append(slug, {"kind": "gate", "id": key, "gateKind": "owner-click", "evidence": dict(ev, reason=reason), "click": d.get("click") or ""}, root)
        _note(slug, key, f"OWNER: {reason}. {d.get('click') or ''}".strip(), root, now)
        return "owner gate recorded"
    if outcome == "tick":
        status.sync(slug, root, replaced_index=replaced_index)
        return "ticked via status sync"
    if outcome == "bump":
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
        it = next(i for i in checklist.items(entries) if i["id"] == item_id)
        if piece_id:                                           # one piece: only its own task is raised, and only its line is stamped
            meta = next(p["meta"] for p in checklist.pieces(it) if p["id"] == piece_id)
            task = meta["task"]
            project = filing.project_for(filing.filed_repo(slug, meta, root))
            filing._post(f"/api/task-anywhere/{task}/premium-priority?project={project['repoRoot']}", {"enabled": True, "by": "operator-ui"})
            checklist.update_piece(it, piece_id, {"bumped": stamp})
        else:
            filing.set_flag(slug, item_id, "premium", True, root)
            entries = checklist.parse(store.read_file(slug, "checklist.md", root))
            it = next(i for i in checklist.items(entries) if i["id"] == item_id)
            it["meta"]["bumped"] = stamp
            it["dirty"] = True
        store.write_file(slug, "checklist.md", checklist.render(entries), root)
        return "premium set"
    if outcome == "refile":
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
        it = next(i for i in checklist.items(entries) if i["id"] == item_id)
        if piece_id:
            checklist.update_piece(it, piece_id, drop=("task", "filed", "carried"))
        else:
            it["meta"].pop("task", None)
            it["meta"].pop("filed", None)
            it["meta"].pop("carried", None)
            it["dirty"] = True
        store.write_file(slug, "checklist.md", checklist.render(entries), root)
        r = filing.file_item(slug, item_id, accept_lint=True, root=root, piece=piece_id or None)
        manager_ledger.append(slug, {"kind": "decision", "outcome": "REFILE", "evidence": {"key": key, "task": r["task"]}}, root)   # once per piece: decide() reads the count
        _note(slug, key, f"task vanished, filed again as {r['task']}", root, now)
        return f"filed again as {r['task']}"
    if outcome == "file-next":
        try:
            r = filing.file_item(slug, item_id, accept_lint=False, root=root, piece=piece_id or None)
        except filing.FilingError as e:
            _keep_refusal(slug, item_id, str(e), root)                 # the entry and its list card show what was refused and why
            _note(slug, key, f"OWNER: not filed automatically: {e}", root, now)
            if "polling language" in str(e) or "choose the repo" in str(e):          # only the owner may accept a lint warning or pick a repo
                manager_ledger.append(slug, {"kind": "gate", "id": key, "gateKind": "owner-click", "evidence": {"reason": str(e)}, "click": "Reword the item or accept the warning, then File it."}, root)
                return "owner gate recorded"
            raise
        manager_ledger.append(slug, {"kind": "decision", "outcome": "FILE-NEXT", "evidence": {"key": key, "task": r["task"]}}, root)
        _note(slug, key, f"filed automatically as {r['task']}", root, now)
        return f"filed {key} as {r['task']}"
    _note(slug, key, reason, root, now)
    return "note written"


def _pipeline_for(unit_repo: str, feature_repo: str, feature_pipeline: str) -> str:
    """The pipeline dir of the repo a unit was filed to; the feature's own when it is the feature repo or not a registered project."""
    if unit_repo == feature_repo:
        return feature_pipeline
    try:
        return filing.project_for(unit_repo)["pipelineDir"]
    except filing.FilingError:
        return feature_pipeline


def candidates(root: Path | None = None, _mtime_cache: dict[str, float] | None = None) -> list[dict]:
    """Every filed, unticked task with where it stands, oldest filing first: an item's own task and each piece's task (item 'FF-4/4c').
    
    Accepts an optional mtime cache from drain() to skip re-reading unchanged files within a drain, and the critical list drain() read once
    (None: read it here).
    """
    out = []
    for f in store.list_features(root):
        slug = f["slug"]
        try:
            repo = grill.target_repo(slug, root)["name"]
            if not repo:
                continue
            pipeline = filing.project_for(repo)["pipelineDir"]
            entries = checklist.parse(store.read_file(slug, "checklist.md", root))
        except (store.StoreError, filing.FilingError):
            continue
        for it in checklist.items(entries):
            if it["ticked"]:
                continue
            pieces = checklist.pieces(it)
            # Each unit is looked up where its task was filed (2026-12-02, carried by hand): the repo filing recorded on it, then the repo its
            # text names, then the feature's (a task filed before 2026-12-21 can sit there although its text names another). Looking in the
            # wrong pipeline reads a task as 'in no queue folder' and files it again ('Critical state' FF-10: a second task 3 minutes later).
            units = [(it["id"], it["meta"], filing.unit_repo(slug, it, None, root))] if it["meta"].get("task") else []
            units += [(f"{it['id']}/{p['id']}", dict(p["meta"], premium=it["meta"].get("premium", "")), filing.unit_repo(slug, it, p, root))
                      for p in pieces if not p["ticked"] and p["meta"].get("task")]
            for key, meta, named in units:
                label = rec = None
                for where in dict.fromkeys((filing.filed_repo(slug, meta, root), named)):
                    label, rec = status.find_task(_pipeline_for(where, repo, pipeline), meta["task"], _mtime_cache=_mtime_cache)
                    if label is not None:
                        break
                out.append({"slug": slug, "item": key, "task": meta["task"], "label": label, "record": rec, "meta": meta,
                            "filed": status._filed_at(meta, rec or {})})
    return sorted(out, key=lambda c: (c["filed"] is None, c["filed"] or datetime.max.replace(tzinfo=timezone.utc)))


def _modes_map(env: dict | os._Environ | None = None) -> dict[str, str]:
    """The effective mode for every outcome under `env` (defaults to os.environ). Used by --tick to surface what each outcome would do."""
    if env is None:
        env = os.environ
    return {outcome: effective_mode(outcome, env) for outcome in OUTCOMES}


def tick(root: Path | None = None, now: datetime | None = None, run_mode: str | None = None, decider=None, _mtime_cache: dict[str, float] | None = None, fps: set[str] | None = None, critical: list[str] | None = None) -> dict:
    """One decision for one item. Returns {'result': 'idle'|'off'|'handled', ...}.

    The global mode (FEATUREFORGE_MANAGER_MODE) gates the whole manager: if it is
    'off', nothing runs. Per-outcome resolution (effective_mode) then narrows each
    outcome's mode; an outcome resolved to 'off' is skipped without a row, 'dry-run'
    writes a row but takes no action, and 'on' acts as before. The row's 'mode' key
    holds the effective mode, never the raw global mode.
    
    Accepts an optional mtime cache from drain() to skip re-reading unchanged files within a drain.
    """
    now = now or datetime.now(timezone.utc)
    global_m = run_mode or mode()
    env = dict(os.environ)
    env["FEATUREFORGE_MANAGER_MODE"] = global_m
    if global_m == "off" or (_root(root) / ".manager-disabled").exists():
        return {"result": "off", "modes": _modes_map(env)}
    decider = decider or decide
    seen = _recent(root, now)
    if critical is None:
        critical = _critical(root, now)
    if fps is None:
        fps = _fingerprints(root)
    index = {}

    def replaced():                      # built at most once per tick, and only when an archived item needs it
        if "index" not in index:
            index["index"] = checkoff.replaced_index(filing.all_projects())
        return index["index"]

    deadline = deadline_minutes(root)
    # JUDGE inside one resolve_task scan session: every queue folder is listed once and every record title read once for all the lookups of this tick
    # (candidates(), file_next.decide, and each archived candidate's status.sync dry run; without it one drain pass parsed 184,515 records).
    # The session is opened per tick and closed BEFORE anything is acted on, so an action never works from an old listing. A tick acts on at most
    # one item, and judging stops at the first one picked, so deferring the act until after the session changes no decision.
    pick = None                          # (row, decision, slug, key, archived, from_file_next): the one action of this tick
    try:
        with resolve_task.scan_session():
            cands = candidates(root, _mtime_cache=_mtime_cache)
            fd = file_next.decide(cands, root, seen=seen, critical=critical)                                # nothing to judge: keep a managed feature fed (file-next)
            if fd is not None:
                eff = effective_mode(fd["outcome"], env)
                if eff != "off":
                    row = {"slug": fd["slug"], "item": fd["key"], "task": "", "outcome": fd["outcome"], "reason": fd["reason"], "mode": eff}
                    pick = (row, fd, fd["slug"], fd["key"], False, True)
            for c in (cands if pick is None else ()):
                age = (now - c["filed"]).total_seconds() / 60 if c["filed"] else None
                archived = c["label"] == "archived"
                facts = gather_facts(c["slug"], c["item"], c["task"], c["label"], root, replaced() if archived else None)
                facts["carried"] = checklist.is_carried(c["meta"], now.timestamp())
                d = decider(c["label"], c["record"], age, c["meta"], deadline, facts)
                if d["outcome"] == "ok" or (c["slug"], c["item"], c["task"], d["outcome"]) in seen:
                    continue
                eff = effective_mode(d["outcome"], env)
                if eff == "off":
                    continue
                row = {"slug": c["slug"], "item": c["item"], "task": c["task"], "outcome": d["outcome"], "reason": d["reason"], "mode": eff}
                if d["outcome"] in ("flag", "bump"):                          # a decision already on record (same fingerprint) is skipped and costs no tick
                    fp = manager_ledger.fingerprint(d["outcome"], c["slug"], dict(facts, item=c["item"], task=c["task"], label=c["label"], rounds=_rounds(c["record"])))
                    if fp in fps:
                        continue
                    row["fp"] = fp
                    fps.add(fp)
                pick = (row, d, c["slug"], c["item"], archived, False)
                break
    except Exception as e:               # the session is already closed here; nothing was acted on in this tick. Say so, then let it raise as before.
        print(f"manager.judge_aborted: {type(e).__name__}: {e} (nothing acted on in this tick; scan session closed)", file=sys.stderr)
        raise
    # ACT outside the session (resolve_task._SCAN is None again): write-ahead intent, the one action, then its result.
    if pick is not None:
        row, d, slug, key, archived, from_file_next = pick
        _append(root, dict(row, kind="intent", at=now.isoformat()))                 # write-ahead: the decision is on record before it is acted on
        if not from_file_next and d["outcome"] not in OUTCOMES:
            done = "error: unknown outcome, held (nothing done)"                  # the list is closed; on record, and not retried for DEDUP_HOURS
        elif row["mode"] == "dry-run":
            done = "dry-run: nothing done"
        else:
            try:
                done = _act(d["outcome"], slug, key, d["reason"], root, now, d, replaced() if archived else None)
            except (store.StoreError, filing.FilingError, checklist.ChecklistError, manager_ledger.LedgerError, KeyError) as e:
                done = f"error: {e}"                                              # on record, and not retried for DEDUP_HOURS
        _append(root, dict(row, kind="result", at=now.isoformat(), done=done))
        return dict(row, result="handled", done=done, modes=_modes_map(env))
    if fd is None and effective_mode("file-next", env) != "off":
        why = file_next.order_problem(root, env)                                     # an order file that cannot be read feeds nothing: say so, once per dedup window
        if why and ("", "order.json", "", "file-next") not in seen:
            row = {"slug": "", "item": "order.json", "task": "", "outcome": "file-next", "reason": why, "mode": effective_mode("file-next", env)}
            _append(root, dict(row, kind="intent", at=now.isoformat()))
            _append(root, dict(row, kind="result", at=now.isoformat(), done="nothing fed: " + why))
    return {"result": "idle", "modes": _modes_map(env)}


DRAIN_MAX = 50


def _critical(root: Path | None, now: datetime) -> list[str]:
    """The critical features, first in line for filing. A list that cannot be read is written to the ledger once per dedup window, and the saved
    order alone decides."""
    slugs = file_next.critical_slugs()
    if slugs is None:
        if ("", "critical", "", "critical-unavailable") not in _recent(root, now):
            row = {"slug": "", "item": "critical", "task": "", "outcome": "critical-unavailable", "mode": "on",
                   "reason": "GET /api/critical gave no usable list", "at": now.isoformat()}
            _append(root, dict(row, kind="intent"))
            _append(root, dict(row, kind="result", done="filing in the saved order"))
        return []
    return slugs


def drain(root: Path | None = None, max_ticks: int = DRAIN_MAX, now: datetime | None = None, run_mode: str | None = None) -> dict:
    """Tick until nothing is left to decide, at most max_ticks times. One wake-up of the trigger runs this once: every filed item that needs a decision gets
    one, and the 24 hour dedup of tick() is what makes it end (an item decided in this drain is not decided again). No sleep and no timer: it returns as
    soon as a tick is idle or off. -> {'result': 'drained', 'ticks', 'handled', 'outcomes': {outcome: count}, 'stopped': 'idle' | 'off' | 'max'}
    
    Maintains an mtime cache within the drain to avoid re-reading unchanged files across ticks.
    """
    limit = max(1, int(max_ticks))
    outcomes: dict[str, int] = {}
    handled = 0
    stopped = "max"
    ticks = 0
    _mtime_cache: dict[str, float] = {}
    fps = _fingerprints(root)
    off = (run_mode or mode()) == "off" or (_root(root) / ".manager-disabled").exists()
    critical = [] if off else _critical(root, now or datetime.now(timezone.utc))          # read once per drain, not once per tick
    watched = watch_paths(root)
    # Initialize cache with current mtimes
    for p in watched:
        try:
            _mtime_cache[p] = Path(p).stat().st_mtime
        except OSError:
            pass
    for _ in range(limit):
        ticks += 1
        r = tick(root, now, run_mode, _mtime_cache=_mtime_cache, fps=fps, critical=critical)
        if r.get("result") != "handled":
            stopped = "off" if r.get("result") == "off" else "idle"
            break
        handled += 1
        outcomes[r.get("outcome")] = outcomes.get(r.get("outcome"), 0) + 1
        # Refresh cache after tick (files may have been modified by the tick)
        for p in watched:
            try:
                _mtime_cache[p] = Path(p).stat().st_mtime
            except OSError:
                continue
    return {"result": "drained", "ticks": ticks, "handled": handled, "outcomes": outcomes, "stopped": stopped}


def watch_paths(root: Path | None = None) -> list[str]:
    """Files the manager reads: each checklist.md, the specific task files in each filed repo's queues, the disabled marker. Pure read.
    
    Returns specific task file paths (not whole queue folders) so the trigger
    only wakes the drain when a filed task actually changes, and so the drain
    can cache parsed content by mtime across ticks.
    """
    r = _root(root)
    paths: set[str] = {str(r / ".manager-disabled")}
    folders: dict[Path, list[Path]] = {}
    for f in store.list_features(root):
        slug = f["slug"]
        paths.add(str(r / slug / "checklist.md"))
        try:
            repo = grill.target_repo(slug, root)["name"]
            if not repo:
                continue
            project = filing.project_for(repo)
            pipeline = Path(project["pipelineDir"])
        except (store.StoreError, filing.FilingError):
            continue
        try:
            entries = checklist.parse(store.read_file(slug, "checklist.md", root))
        except store.StoreError:
            continue
        for it in checklist.items(entries):
            if it["ticked"]:
                continue
            units = [(it["meta"], filing.unit_repo(slug, it, None, root))] if it["meta"].get("task") else []
            units += [(p["meta"], filing.unit_repo(slug, it, p, root))
                      for p in checklist.pieces(it) if not p["ticked"] and p["meta"].get("task")]
            for meta, named in units:
                name = f"{meta['task']}.json"
                for where in dict.fromkeys((filing.filed_repo(slug, meta, root), named)):
                    q = Path(_pipeline_for(where, repo, str(pipeline))) / "queue"
                    if q not in folders:
                        # The folders status.find_task looks in, listed once per pipeline; no task file is listed, no resolve_task fallback.
                        folders[q] = [q / s for s in status.QUEUE_STATES] + [q / "done" / "_archived_no_action"]
                        folders[q] += [*(q / "done" / "_archived").glob("*/"), *(q / "drafting").rglob("*/")]
                    paths.update(str(d / name) for d in dict.fromkeys(folders[q]) if (d / name).is_file())
    return sorted(paths)


def next_due(root: Path | None = None, now: datetime | None = None) -> str | None:
    """Earliest future ISO time a filed unticked task crosses a threshold decide() acts on; None if none. Pure read."""
    now = now or datetime.now(timezone.utc)
    deadline = deadline_minutes(root)
    best = None
    for c in candidates(root):
        if c["filed"] is None:
            continue
        mins = []
        if c["label"] in UNCLAIMED and c["meta"].get("premium") != "true" and not c["meta"].get("bumped"):
            mins.append(UNCLAIMED_MIN)
        if c["label"] in STALLED:
            mins.append(STALLED_MIN)
        if deadline is not None and c["label"] is not None and c["label"] not in ("done", "archived"):
            mins.append(deadline)
        for m in mins:
            t = c["filed"] + timedelta(minutes=m)
            if t > now and (best is None or t < best):
                best = t
    return best.strftime("%Y-%m-%dT%H:%M:%SZ") if best else None


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m server.core.manager")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--tick", action="store_true")
    g.add_argument("--drain", action="store_true", help="tick until idle (what the trigger starts on a wake-up)")
    g.add_argument("--watch-paths", action="store_true")
    g.add_argument("--next-due", action="store_true")
    ap.add_argument("--max", type=int, default=DRAIN_MAX, help="most ticks one --drain may take")
    ap.add_argument("root", nargs="?")
    try:
        a, unknown = ap.parse_known_args(argv)
    except SystemExit as e:
        # argparse prints its own error message (e.g. mutual-exclusion) to stderr;
        # parse_known_args swallows that output, so re-emit it explicitly.
        msg = getattr(e, "msg", None)
        if msg is not None:
            print(f"error: {msg}", file=sys.stderr)
        raise
    if unknown:
        print(
            f"error: unrecognized arguments: {' '.join(unknown)}",
            file=sys.stderr,
        )
        return 2
    root = Path(a.root) if a.root else None
    try:
        if a.watch_paths:
            out = watch_paths(root)
        elif a.next_due:
            out = next_due(root)
        elif a.drain:
            out = drain(root, a.max)
        else:
            out = tick(root)
    except (store.StoreError, filing.FilingError, checklist.ChecklistError) as e:
        # Expected domain failures are reported as JSON with exit 0; unexpected
        # errors (FileNotFoundError, PermissionError, RuntimeError, ...) propagate
        # so callers can distinguish "worked but empty" from "crashed".
        out = {"error": str(e)}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
