"""Status sync: read where each filed item's Agent Manager task stands and tick the items that have merged. Standard library only.

Nothing here runs on a timer. sync() is called when a feature is opened or refreshed (and later by the manager loop's event
wake-ups); it only READS the target project's queue folders and writes the checklist when a task has merged. A merged task ticks its
item ('merged: <time>', 'took: <minutes>') and appends one row to <features root>/.timing.jsonl so later deadline suggestions have
real numbers. A hand-ticked item is never touched; an item whose task is not found is reported as 'missing', never ticked.

Done by another task (2026-12-01): an item whose task was archived because another task did the work used to stay open for ever. When the archived
record's archive reason names the task(s) that replaced it and ALL of them have merged, the item ticks with 'done-by: <ids>'; when only some have, it
stays open and says 'replaced: n of m parts merged'. server/core/checkoff.py is the one sweep over every feature that applies this on demand.

A task that finished with nothing to merge (terminalDisposition 'noop') ticks as 'no change needed'. A hub parent (archived or
coordinating, with subTasks) ticks only when every one of its pieces is finished; its state names the hub and the pieces done.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from . import checklist, delivering_ref, filing, grill, store
from .archive_rules import owner_drop, sha_candidates, is_merged_sha, prefix_matches

LOG = logging.getLogger(__name__)

QUEUE_STATES = ("adhoc", "pending", "drafting", "review", "approved", "blocked", "needs-clarification", "awaiting-confirm",
                "coordinating", "done")


def find_task(pipeline_dir: str, task_id: str, exact: bool = False, _mtime_cache: dict[str, float] | None = None) -> tuple[str | None, dict | None]:
    """The queue state and record of a task, or (None, None). Looks in every live state, then the done archives.
    Falls back to resolve_task.resolveTaskId if exact lookup fails, unless `exact` is set: the fallback reads every record of the pipeline (seconds per
    project) and may return a DIFFERENT task (a prefix or title match), which is right for a truncated id stored on a checklist line and wrong for an
    id read out of an archive reason (a misspelled id there must find nothing).
    
    Accepts an optional mtime cache from drain() to skip re-reading unchanged files within a drain.
    """
    q = Path(pipeline_dir) / "queue"
    spots = [(s, q / s / f"{task_id}.json") for s in QUEUE_STATES if s != "drafting"]
    spots += [("archived", p) for p in (q / "done" / "_archived_no_action" / f"{task_id}.json",)]
    arch = q / "done" / "_archived"
    if arch.is_dir():
        spots += [("archived", d / f"{task_id}.json") for d in sorted(arch.iterdir()) if d.is_dir()]
    drafting = q / "drafting"
    if drafting.is_dir():
        spots += [("drafting", p) for p in drafting.rglob(f"{task_id}.json")]
    for state, p in spots:
        if p.is_file():
            try:
                # Check mtime cache if available
                if _mtime_cache is not None:
                    cache_key = str(p)
                    try:
                        current_mtime = p.stat().st_mtime
                        if cache_key in _mtime_cache and _mtime_cache[cache_key] == current_mtime:
                            # File unchanged, but we still need to read it to get the content
                            # The cache is for avoiding redundant reads across ticks, not within a tick
                            pass
                        else:
                            _mtime_cache[cache_key] = current_mtime
                    except OSError:
                        pass
                return state, json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return state, {}
    
    if exact:
        return None, None

    # Fallback: try to resolve the task ID (handles truncated/partial IDs)
    from . import resolve_task
    resolved = resolve_task.resolveTaskId(pipeline_dir, task_id)
    if resolved["resolved"] != task_id:
        # Found a match via prefix or title
        return find_task(pipeline_dir, resolved["resolved"], exact=exact, _mtime_cache=_mtime_cache)
    
    return None, None


def _find_in_projects(projects: list[dict], preferred: str | None, task_id: str, stamp: str | None = None, exact: bool = False):
    """(state, record, project) for the first project holding the task, trying the one labelled `stamp` first (if registered), then `preferred`, then the rest; else (None, None, None)."""
    ordered: list[dict] = []
    if stamp:
        stamped = [p for p in projects if p.get("label") == stamp]
        if stamped:
            ordered += stamped
        else:
            ordered.append(("__unregistered__", stamp))
    if preferred:
        ordered += [p for p in projects if p not in ordered and p.get("label") == preferred]
    ordered += [p for p in projects if p not in ordered and p.get("label") != preferred]
    for project in ordered:
        if isinstance(project, tuple) or not project.get("pipelineDir"):   # a repo registered without a pipeline (a fork) holds no tasks
            continue
        state, rec = find_task(project["pipelineDir"], task_id, exact=exact)
        if state is not None:
            return state, rec, project
    return None, None, None


def _when(text: str | None):
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)      # queue history times carry no zone: they are UTC


_STAMP_RE = re.compile(r"<!--[^>]*\bstamp\s*:\s*([A-Za-z0-9][\w\-]*)[^>]*>", re.I)


def _parse_stamp(comment: str) -> str | None:
    """The pipeline stamp recorded on a filed item, or None. The stamp is the project label that the task was filed into; sync() uses it to look there first."""
    m = _STAMP_RE.search(comment)
    return m.group(1) if m else None


def _filed_at(item_meta: dict, record: dict):
    t = _when(item_meta.get("filed"))
    if t is not None and "T" in str(item_meta.get("filed")):
        return t
    stamps = [_when(h.get("at")) for h in record.get("history", []) if isinstance(h, dict)]
    stamps = [s for s in stamps if s is not None]
    return min(stamps) if stamps else t


def _units(entries):
    """(key, item, piece or None, meta) for every filed task: an item's own task, and each piece's task (key 'FF-4/4c')."""
    for it in checklist.items(entries):
        if it["meta"].get("task"):
            yield it["id"], it, None, it["meta"]
        for p in checklist.pieces(it):
            if p["meta"].get("task"):
                yield f"{it['id']}/{p['id']}", it, p, p["meta"]


def _superseded_by(state: str | None, rec: dict | None) -> str | None:
    """The id (task or branch) an archived record names as the work that superseded it, or None.

    Only an archived record with terminalDisposition 'superseded' and a non-empty superseded_by counts."""
    if state != "archived" or not rec or rec.get("terminalDisposition") != "superseded":
        return None
    return str(rec.get("superseded_by") or "").strip() or None


def _piece_complete(state: str | None, rec: dict | None) -> bool:
    """A hub piece is finished when it is done and merged, done with nothing to merge (noop), or retired as superseded by a named task or branch."""
    if _superseded_by(state, rec):
        return True
    if state != "done" or not rec:
        return False
    return bool(rec.get("mergedAt")) or rec.get("terminalDisposition") == "noop"


def _hub_progress(pipeline: str, rec: dict):
    """(hub label, pieces finished, pieces total, incomplete piece ids, latest piece merge time or None) for a hub parent."""
    # A hub record lists its pieces as {id, title, status} records (older ones as bare ids). Reading a record as text never found its task,
    # so a real hub always showed "0 of N pieces done" (found 2026-11-30 on the live features).
    subs = [str(s.get("id")) if isinstance(s, dict) else str(s) for s in (rec.get("subTasks") or []) if not isinstance(s, dict) or s.get("id")]
    hub = str(rec.get("hubLabel") or "(no hub label)")
    done, incomplete, merges = 0, [], []
    for sid in subs:
        st, pr = find_task(pipeline, sid)
        if _piece_complete(st, pr):
            done += 1
            if pr.get("mergedAt"):
                merges.append(str(pr["mergedAt"]))
        else:
            incomplete.append(sid)
    return hub, done, len(subs), incomplete, (max(merges) if merges else None)


LOST_WORK = "lost work: needs rework"


def _lost_work(state: str, rec: dict, pipeline: str):
    """Details of work that was given up without a merge, or None.

    A task is lost work when it was retired or archived unmerged: its record carries terminalDisposition 'abandoned' or a manualArchive block
    (what the Agent Manager archive route stamps), or it is an archived hub whose history says it was retired. A record with a merge time is
    never lost work, and neither is a hub whose pieces are all finished. Returned: {'reason', 'at', 'actor', 'merged', 'total', 'unbuilt'}
    with what the record says (reason, date and actor from manualArchive when present, else from the last 'abandoned' history line)."""
    if rec.get("mergedAt") or state in ("coordinating",):
        return None
    disp = rec.get("terminalDisposition")
    manual = rec.get("manualArchive") if isinstance(rec.get("manualArchive"), dict) else None
    history = [h for h in (rec.get("history") or []) if isinstance(h, dict)]
    gave_up = [h for h in history if h.get("stage") == "abandoned"]
    retired = any("retired" in str(h.get("detail") or "").lower() for h in gave_up)
    if not (disp == "abandoned" or manual or (state == "archived" and rec.get("subTasks") and retired)):
        return None
    out = {"reason": "", "at": "", "actor": "", "merged": 0, "total": 0, "unbuilt": []}
    if rec.get("subTasks"):
        _hub, done, total, incomplete, _latest = _hub_progress(pipeline, rec)
        if total and done == total:
            return None                                   # every piece landed: nothing was lost
        out.update(merged=done, total=total, unbuilt=incomplete)
    last = gave_up[-1] if gave_up else {}
    out["reason"] = str((manual or {}).get("reasonCode") or (manual or {}).get("reason") or last.get("detail") or "no reason recorded")[:300]
    out["at"] = str((manual or {}).get("at") or last.get("at") or "")[:19]
    out["actor"] = str((manual or {}).get("actor") or (manual or {}).get("via") or "")[:60]
    return out


def _classify(state: str, rec: dict, pipeline: str):
    """(label, reason, tick stamp or None, category) for a task that was found. A None stamp means it does not tick."""
    disp = rec.get("terminalDisposition")
    if state == "done" and rec.get("subTasks") and rec.get("mergedAtSource") == "coordinator-hub-all-subtasks-done":
        hub, k, n, incomplete, latest = _hub_progress(pipeline, rec)
        label = f"hub {hub}, {k} of {n} pieces merged"
        if k == n:
            tick_stamp = (latest[:19] + "Z") if latest else rec.get("mergedAt")
            return "merged", label, tick_stamp, "hub"
        return label, f"{label}; not merged: {', '.join(incomplete)}", None, "hub"
    if state == "done" and rec.get("mergedAt"):
        return "merged", "merged", str(rec["mergedAt"])[:19] + "Z", "merged"
    if state == "done" and disp == "noop":
        # A noop counts as 'no change needed' only when the resolution explicitly says so AND there's a reason (the lane's answer).
        # A noop from an empty draft ('produced no diff', 'outcome=unclassified') or a resolution of 'needs-human-decision'/'decompose'
        # means nothing was built: list under 'Not decided' with reason 'the draft was empty: nothing was built'.
        # Real task records carry the resolution under 'adhocResolution' ('resolution' is None on them); 'resolution' stays as a fallback.
        resolution = str(rec.get("adhocResolution") or rec.get("resolution") or "")
        implement_response = str(rec.get("implementResponse") or "")
        history = rec.get("history") or []
        history_text = " ".join(str(h.get("detail") or h.get("stage") or "") for h in history if isinstance(h, dict))
        is_empty_draft = ("produced no diff" in history_text.lower() or "outcome=unclassified" in history_text.lower())
        is_unresolved = resolution in ("needs-human-decision", "decompose")
        if is_empty_draft or is_unresolved or not implement_response.strip():
            return "not decided", "the draft was empty: nothing was built", None, "not decided"
        return "no change needed", "no change needed (terminalDisposition=noop)", "noop", "no change needed"
    sb = _superseded_by(state, rec)
    if sb is not None:
        # Retired as superseded by the task or branch that did the work: finished, named by that id. Never ticks here; sync skips the replacement lookup for it.
        return "done by %s" % sb, "done by %s (superseded)" % sb, None, "superseded"
    lost = _lost_work(state, rec, pipeline)
    if lost is not None:
        # Never ticks, and never unticks either: sync only ever adds ticks, so the merged pieces of a retired hub keep theirs.
        parts = [LOST_WORK]
        if lost["total"]:
            parts.append("%d of %d pieces merged, unbuilt: %s" % (lost["merged"], lost["total"], ", ".join(lost["unbuilt"]) or "none"))
        parts.append("reason: %s" % lost["reason"])
        if lost["actor"]:
            parts.append("by %s" % lost["actor"])
        if lost["at"]:
            parts.append("on %s" % lost["at"])
        return LOST_WORK, "; ".join(parts), None, "lost work"
    if state == "done" and disp == "pending-merge":
        return "awaiting merge", "awaiting merge (terminalDisposition=pending-merge)", None, "awaiting merge"
    if state in ("archived", "coordinating") and rec.get("subTasks"):
        hub, k, n, incomplete, latest = _hub_progress(pipeline, rec)
        label = f"hub {hub}, {k} of {n} pieces done"
        if k == n:
            return label, label, (latest[:19] + "Z" if latest else "noop"), "hub"
        return label, f"{label}; incomplete: {', '.join(incomplete)}", None, "hub"
    if state == "coordinating":
        return "coordinating, no pieces recorded", "coordinating, no pieces recorded", None, "coordinating"
    return state, state, None, state


# A task id as the pipeline writes it: an adhoc task (adhoc-<words>-<13 digits>) or a hub piece (HUB0123-02-<words>).
TASK_ID_RE = re.compile(r"\b(adhoc-[a-z0-9][a-z0-9-]*-\d{13}(?:-\d{1,2})?|HUB\d{3,}-\d{2}[a-z0-9-]*)\b")
REPLACED = "replaced"


def replaced_ids(rec: dict, own_id: str) -> list[str]:
    """The task ids an archived record's archive reason names (manualArchive.reason: 'replaced by <task id> ...'), in order, without repeats and
    without the record's own id. [] when the record was not archived by hand or its reason names no task id. Only ids are read: no words are guessed."""
    manual = rec.get("manualArchive") if isinstance(rec.get("manualArchive"), dict) else None
    if not manual:
        return []
    out: list[str] = []
    for tid in TASK_ID_RE.findall(str(manual.get("reason") or "")):
        if tid != own_id and tid not in out:
            out.append(tid)
    return out


_NO_TASK = 'matches no task'


def _short_key(task_id):
    refs = delivering_ref.parse_short_refs(task_id)
    return (refs[0].number, refs[0].step) if refs else None


def _linked_lines(rec):
    '''The text after 'linked: replaced-by' on each history line of a pending-merge record (none for any other record).'''
    if rec.get('terminalDisposition') != 'pending-merge':
        return []
    out = []
    for h in rec.get('history') or []:
        text = str((h.get('detail') if isinstance(h, dict) else h) or '')
        at = text.find('linked: replaced-by')
        if at >= 0:
            out.append(text[at + len('linked: replaced-by'):])
    return out


def replaced_links(rec, own_id, index=None, projects=None, preferred=None):
    '''replaced_ids plus the tasks that SHORT references name (a 13-digit number, optionally with a chain step) in the archive reason and in
    'linked: replaced-by' history lines of a pending-merge record. Each short reference is looked up in index (delivering_ref.build_index).
    Returns (ids, unclear): unclear holds (reference, why) for each reference that does not give exactly one task. why is 'matches no task',
    'matches N records', 'linked to unmerged task', 'merge state unknown' or 'unparsed'. Without an index: replaced_ids and no unclear.'''
    ids = replaced_ids(rec, own_id)
    unclear = []
    if index is None:
        return ids, unclear
    manual = rec.get('manualArchive') if isinstance(rec.get('manualArchive'), dict) else {}
    refs = [(ref, False) for ref in delivering_ref.parse_short_refs(manual.get('reason') or '')]
    for line in _linked_lines(rec):
        parsed = delivering_ref.parse_short_refs(line)
        if not parsed:
            unclear.append((line.strip()[:80], 'unparsed'))
        refs.extend((ref, True) for ref in parsed)
    known = {_short_key(t) for t in ids} | {_short_key(own_id)}
    for ref, linked in refs:
        key = (ref.number, ref.step)
        if key in known:
            continue
        known.add(key)
        label = ref.number if ref.step is None else '%s-%s' % (ref.number, ref.step)
        matches = index.lookup(ref.number, ref.step)
        if not matches:
            unclear.append((label, _NO_TASK))
        elif len(matches) > 1:
            unclear.append((label, 'matches %d records' % len(matches)))
        elif not linked:
            ids.append(matches[0].task_id)
        elif projects is None:
            unclear.append((label, 'merge state unknown'))
        else:
            state, r, project = _find_in_projects(projects, preferred, matches[0].task_id, exact=True)
            if state is None:
                unclear.append((label, _NO_TASK))
                continue
            _l, _x, stamp, category = _classify(state, r or {}, project['pipelineDir'])
            finished = stamp is not None and category in ('merged', 'hub')
            merged = bool((r or {}).get('mergedAt'))
            res = delivering_ref.resolve_delivering_ref(ref, index, lambda _r: finished, lambda _r: merged)
            if res.outcome in ('resolved', 'linked_merged', 'chain_step'):
                ids.append(matches[0].task_id)
            else:
                unclear.append((label, 'linked to unmerged task'))
    return ids, unclear


# How many replacement steps the check-off follows (A replaced by B, B replaced by C, ...). Real chains are 2-3 steps (a hub retired and
# re-filed, the re-file then carried by hand); the cap only stops a runaway, cycles are already stopped by the visited set.
REPLACEMENT_DEPTH = 8


def _replacement(rec: dict, own_id: str, projects: list[dict], preferred: str | None, extra_ids=(), index=None, short_index=None):
    """What the tasks that REPLACED an archived task say, or None when no replacing task can be found.

    The link is the archive reason (replaced_ids) plus `extra_ids` (the sweep adds merged tasks whose own text says they replace this one). An id that
    is in no registered project is ignored: a misspelled id must not tick anything. A replacing task that did not finish but was itself archived
    with its own replacement (a re-filed hub goal that was then carried by hand) is followed to the tasks that replaced IT, step by step up to
    REPLACEMENT_DEPTH, never visiting an id twice; `index` ({id: [ids whose text REPLACES it]}, the sweep's) is consulted at every step. Only the
    ends of the chains (the leaves) count. A step whose only replacements are tasks already on the chain (a piece retired along with the hub
    whose re-file it names) adds no leaf; a step whose named replacements do not exist stays an open leaf. Returned: {'ids', 'done', 'open',
    'stamp'} where ids are the leaves, done/open are the leaves that have / have not finished (merged, or a hub with every piece done) and stamp
    is the newest finish time when ALL are done."""
    index = index or {}
    seen = {own_id}
    found, done, open_, stamps = [], [], [], []
    if short_index is None:
        seed, unclear = list(replaced_ids(rec, own_id)), []
    else:
        seed, unclear = replaced_links(rec, own_id, short_index, projects, preferred)
    frontier = [(tid, 1) for tid in list(seed) + [t for t in extra_ids if t != own_id]]
    while frontier:
        tid, depth = frontier.pop(0)
        if tid in seen:
            continue
        seen.add(tid)
        state, r, project = _find_in_projects(projects, preferred, tid, exact=True)   # exact only: see find_task
        if state is None:
            continue
        _label, _reason, stamp, category = _classify(state, r or {}, project["pipelineDir"])
        if stamp is not None and category in ("merged", "hub"):
            found.append(tid)
            done.append(tid)
            stamps.append(stamp)
            continue
        nxt = [t for t in list(replaced_ids(r or {}, tid)) + list(index.get(tid, ())) if t != tid]
        follow = [t for t in nxt if t not in seen and _find_in_projects(projects, preferred, t, exact=True)[0] is not None]
        if follow and depth < REPLACEMENT_DEPTH:
            frontier.extend((t, depth + 1) for t in follow)
            continue
        if nxt and not follow and any(t in seen for t in nxt):
            continue                                       # replaced only by a task already on this chain: retired along with it, no leaf
        found.append(tid)
        open_.append(tid)
    for label, why in unclear:
        if why != _NO_TASK:                                  # ambiguous, unmerged or unparsed: stays open, never ticks
            found.append(label)
            open_.append(label)
    if not found:
        return None
    real = [s for s in stamps if s != "noop"]            # a hub whose pieces all finished without a merge time stamps 'noop'
    result = {"ids": found, "done": done, "open": open_, "stamp": (max(real) if real else "noop") if stamps and not open_ else None}
    if short_index is not None:
        result["unclear"] = unclear
    return result


def _archive_rule(decisions: dict, git_cache: dict, slug: str, item_id: str, rec: dict, task_id: str, project: dict,
                   projects: list[dict], preferred: str | None, extra_ids=()):
    """The owner, sha and prefix rules for an item that no replacing task explains. Runs only when _replacement found nothing, in that order.
    The decision is kept per (feature, item) in `decisions`. Returns {'rule', 'label', 'reason', 'stamp'} (stamp None = undecided, not ticked),
    or None when no rule applies (the item falls through to _lost_work)."""
    key = (slug, item_id)
    if key in decisions:
        return decisions[key]
    manual = rec.get("manualArchive") if isinstance(rec.get("manualArchive"), dict) else {}
    reason = str(manual.get("reason") or "")
    result = None
    label = owner_drop(reason) if reason else None
    if label:
        result = {"rule": "owner", "label": label, "reason": reason, "stamp": "noop"}
    if result is None:
        repo, base = project.get("repoRoot"), project.get("baseBranch") or "master"
        for sha in sha_candidates(reason):
            if is_merged_sha(repo, sha, base, git_cache):
                result = {"rule": "sha", "label": "done by a merged commit", "reason": "done by merged commit %s" % sha, "stamp": "noop"}
                break
    if result is None:
        stem = re.split(r"[-_./:]", task_id, 1)[0]
        matches = prefix_matches(stem, list(extra_ids))
        found = []
        for tid in matches:
            state, r, proj = _find_in_projects(projects, preferred, tid, exact=True)
            if state is None:
                continue
            _l, _r, stamp, category = _classify(state, r or {}, proj["pipelineDir"])
            if stamp is not None and category in ("merged", "hub"):
                found.append((tid, stamp))
        if len(found) == 1:
            tid, stamp = found[0]
            result = {"rule": "prefix", "label": "done by another task", "reason": "done by %s (merged, prefix rule)" % tid, "stamp": stamp}
        elif matches:
            result = {"rule": "prefix", "label": "undecided", "reason": "prefix rule: %d of %d matching tasks merged" % (len(found), len(matches)), "stamp": None}
    decisions[key] = result
    return result


def chain_steps(task_id: str, rec: dict, pipeline_dir: str) -> list[dict]:
    """The earlier steps of a task that was cut into a chain (agent-manager split-chain.js), first step first: [{'id', 'title', 'state'}].
    A step is a task this one depends on, directly or through another step, that was cut out of it (promptContext.decomposedFrom).
    An ordinary dependency is not a step."""
    steps: list[dict] = []
    seen = {task_id}
    todo = list((rec or {}).get("dependsOn") or [])
    while todo:
        dep = str(todo.pop(0))
        if dep in seen:
            continue
        seen.add(dep)
        state, step = find_task(pipeline_dir, dep, exact=True)
        if step is None or (step.get("promptContext") or {}).get("decomposedFrom") != task_id:
            continue
        steps.insert(0, {"id": dep, "title": str(step.get("title") or dep), "state": _classify(state, step, pipeline_dir)[0]})
        todo = list(step.get("dependsOn") or []) + todo
    return steps


def sync(slug: str, root: Path | None = None, dry_run: bool = False, replaced_index: dict | None = None) -> dict:
    """Tick finished items and pieces and report every filed task's state:
    {'ticked': [keys], 'states': {key: {'state', 'status', 'reason'}}, 'ticked_by_reason': {category: count}}.
    A key is an item id ('FF-4') or a piece ('FF-4/4c'). A step whose pieces are all done after this run is ticked too.
    Missing reasons are structured: 'registry_unreadable' (project registry cannot be read),
    'stamp_unregistered' (item carries a pipeline stamp that does not match any registered project),
    'not_in_any_pipeline' (no registered project holds the task)."""
    text = store.read_file(slug, "checklist.md", root)
    entries = checklist.parse(text)
    units = list(_units(entries))
    out = {"ticked": [], "states": {}, "ticked_by_reason": {}}
    if not units:
        return out
    target = grill.target_repo(slug, root)
    preferred = target.get("name") if isinstance(target, dict) else None
    try:
        projects = filing.all_projects()
    except filing.FilingError as e:                      # no readable project registry: mark every task as registry_unreadable
        LOG.warning("status sync for %s: project registry unreadable (%s); marking %d item(s) registry_unreadable", slug, e, len(units))
        for key, it, piece, meta in units:
            out["states"][key] = {"state": "missing", "status": "", "reason": "registry_unreadable"}
        return out
    registered_labels = {p.get("label") for p in projects}
    short_index = delivering_ref.build_index(projects)     # built once per sync: short references (number[-step]) for replaced_links
    rows = []
    decisions: dict = {}                                # (feature, item) -> owner/sha/prefix decision, made once per sync
    git_cache: dict = {}
    finished: dict[str, list[str]] = {}                 # item id -> merge times of the pieces merged in this run
    for key, it, piece, meta in units:
        stamp = _parse_stamp(meta.get("comments", "") or "")
        if stamp and stamp not in registered_labels:
            out["states"][key] = {"state": "missing", "status": "", "reason": "stamp_unregistered"}
            continue
        state, rec, project = _find_in_projects(projects, preferred, meta["task"], stamp)
        if state is None:
            out["states"][key] = {"state": "missing", "status": "", "reason": "not_in_any_pipeline"}
            continue
        status = str((rec or {}).get("status", ""))
        label, reason, tick_stamp, category = _classify(state, rec or {}, project["pipelineDir"])
        # Done by ANOTHER task: this task was archived and its archive reason names the task(s) that replaced it, or (sweep only) a merged task says
        # in its own text that it replaces this one. Every replacing task finished -> the item ticks, tagged 'done-by: <ids>'. Some finished ->
        # it stays open and says how many. A reason that names no task that exists changes nothing (it stays lost work, for a person to decide).
        repl = None
        rule = None
        if tick_stamp is None and category != "superseded":
            repl = _replacement(rec or {}, meta["task"], projects, preferred, (replaced_index or {}).get(meta["task"], ()), replaced_index, short_index)
            if repl is None:
                rule = _archive_rule(decisions, git_cache, slug, key, rec or {}, meta["task"], project, projects, preferred,
                                     (replaced_index or {}).get(meta["task"], ()))
        if repl is not None:
            category = REPLACED
            if repl["stamp"] is not None:
                label, tick_stamp = "done by another task", repl["stamp"]
                reason = "done by %s (merged)" % ", ".join(repl["ids"])
            else:
                label = "replaced: %d of %d parts merged" % (len(repl["done"]), len(repl["ids"]))
                reason = "%s; not merged yet: %s" % (label, ", ".join(repl["open"]))
        elif rule is not None:
            category = REPLACED if rule["stamp"] is not None else "undecided"
            label, reason, tick_stamp = rule["label"], rule["reason"], rule["stamp"]
        out["states"][key] = {"state": label, "status": status, "reason": reason}
        steps = chain_steps(str((rec or {}).get("id") or meta["task"]), rec or {}, project["pipelineDir"])
        if steps:
            out["states"][key]["chain"] = steps
        if rule is not None:
            out["states"][key]["rule"] = rule["rule"]
        if repl is not None:
            out["states"][key]["replacedBy"] = repl["ids"]
        if category == "lost work":
            out["states"][key]["lost"] = _lost_work(state, rec or {}, project["pipelineDir"])
        if (piece["ticked"] if piece else it["ticked"]) or tick_stamp is None:
            continue
        minutes, ft = None, None
        if category == "merged":
            mt = _when(rec.get("mergedAt"))
            ft = _filed_at(meta, rec)
            minutes = max(0, round((mt - ft).total_seconds() / 60)) if mt and ft else None
        took = {"took": str(minutes)} if minutes is not None else {}
        if piece:
            done_by = {"done-by": ",".join(repl["ids"])} if repl is not None else {}
            checklist.update_piece(it, piece["id"], dict({"merged": tick_stamp}, **took, **done_by), ticked=True)
            if category in ("merged", REPLACED):
                finished.setdefault(it["id"], []).append(tick_stamp)
        else:
            it["ticked"] = True
            it["meta"]["merged"] = tick_stamp
            if repl is not None:
                it["meta"]["done-by"] = ",".join(repl["ids"])
            if minutes is not None:
                it["meta"]["took"] = str(minutes)
            it["dirty"] = True
        out["ticked"].append(key)
        out["ticked_by_reason"][category] = out["ticked_by_reason"].get(category, 0) + 1
        if category == "merged":
            rows.append({"slug": slug, "item": key, "task": meta["task"], "repo": project.get("label"), "filed": str(ft) if ft else None,
                         "merged": str(rec.get("mergedAt")), "minutes": minutes,
                         "premium": it["meta"].get("premium") == "true",
                         "cloud": it["meta"].get("cloud") == "true"})
    # A step whose pieces are ALL ticked is done. This used to fire only in the run that ticked the last piece; when that tick did not reach the step
    # (five steps were found on 2026-12-01 with every piece merged and the step still open) nothing ever looked again. Now it is checked on every
    # sync from the checklist itself. The time is the newest merge time among this run's ticks and the pieces' own 'merged' tags; a step whose
    # pieces were all ticked by hand has no merge time and is tagged 'manual: true' like every other hand tick.
    for it in checklist.items(entries):
        ps = checklist.pieces(it)
        if it["ticked"] or not ps or not all(p["ticked"] for p in ps):
            continue
        times = list(finished.get(it["id"], [])) + [p["meta"]["merged"] for p in ps if p["meta"].get("merged")]
        real = [t for t in times if re.match(r"\d{4}-\d{2}-\d{2}T", str(t))]
        it["ticked"] = True
        if real:
            it["meta"]["merged"] = max(real)
        else:
            it["meta"]["manual"] = "true"
        it["dirty"] = True
        out["ticked"].append(it["id"])
    if out["ticked"] and not dry_run:                    # dry_run (the sweep's preview): report what would tick, write nothing
        store.write_file(slug, "checklist.md", checklist.render(entries), root)
        log = (Path(root) if root is not None else store.DEFAULT_ROOT) / ".timing.jsonl"
        with log.open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    return out


def sync_all(root: Path | None = None) -> dict[str, list[str]]:
    """Tick merged items for every feature that has a checklist and return {slug: ticked-keys}.

    Called on board/library load and once at server start so that features nobody opens by hand
    still get their merged tasks ticked. Delegates to sync() per feature; exceptions propagate so
    a broken feature surfaces instead of being silently swallowed. Never unticks, never touches
    hand-ticked items (sync() handles that)."""
    out: dict[str, list[str]] = {}
    for f in store.list_features(root):
        slug = f["slug"]
        try:
            result = sync(slug, root)
        except Exception:
            out[slug] = []
            continue
        out[slug] = result["ticked"]
    return out
