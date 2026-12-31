"""One-click refile of lost work (feature 'lost-work-shows-on-its-feature-...', item FF-1/1c).

An item (or one piece of an item) whose Agent Manager task was retired or archived without a merge shows as 'lost work: needs rework'
(status.LOST_WORK, decided by status._lost_work). The Refile button calls refile_lost(), which creates new tasks only for the work that was
not merged and points the checklist line at them:

  - a lost hub: one new task per unbuilt hub piece, copying that piece's own text, each waiting for the one before (they were a chain);
  - a lost single task: one new task with the item's (or piece's) current text, built the same way the File button builds it.

The feature link is carried (featureSlug and the feature-forge raisedFrom), the old task id is kept in a 'refiled-from' field on the line,
and the same lost task is never refiled twice. Nothing refiles by itself: this runs only when the owner presses the button.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import checklist, filing, grill, status
from .filing import FilingError


def _target(it: dict, item_id: str, piece: str | None):
    """(entry to change, key shown to the owner). The entry is the item itself, or the named piece of it."""
    if piece is None:
        return it, item_id
    match = [p for p in checklist.pieces(it) if p["id"] == piece]
    if not match:
        raise FilingError(f"{item_id} has no piece {piece}")
    return match[0], f"{item_id}/{piece}"


def _project_of(slug: str, entry: dict, root):
    """(project, state, record) of the entry's task, looked up the way status.sync looks it up (pipeline stamp first, then the feature's repo)."""
    old = entry["meta"].get("task")
    target = grill.target_repo(slug, root)
    preferred = target.get("name") if isinstance(target, dict) else None
    stamp = filing.parse_pipeline_stamp(entry["meta"].get("pipeline") or "")
    state, rec, project = status._find_in_projects(filing.all_projects(), preferred, old, stamp)
    return project, state, rec or {}


OPEN_QUEUE_STATES = ("adhoc", "pending", "drafting", "review", "approved", "awaiting-confirm", "blocked", "needs-clarification", "coordinating")


def _replaced_ids(entry: dict) -> list[str]:
    """The task ids a refile replaces: the entry's current task header and the ids it was refiled from before."""
    out: list[str] = []
    for x in [entry["meta"].get("task") or ""] + (entry["meta"].get("refiled-from") or "").split(","):
        if x and x not in out:
            out.append(x)
    return out


def _write_record(path: Path, rec: dict) -> None:
    path.write_text(json.dumps(rec, indent=2), encoding="utf-8")


def _redirect_followers(replaced: list[str], new_id: str, item_id: str, stamp: str) -> tuple[list[dict], list[str]]:
    """Point each open queue record whose dependsOn names a replaced id at new_id, in every registered pipeline.
    Returns (moved records as {id, old, new}, messages for followers that could not be moved)."""
    moved: list[dict] = []
    problems: list[str] = []
    if not replaced:
        return moved, problems
    pipelines: list[str] = []
    for project in filing.all_projects():
        if project.get("pipelineDir") and project["pipelineDir"] not in pipelines:
            pipelines.append(project["pipelineDir"])
    for pipe in pipelines:
        for state in OPEN_QUEUE_STATES:
            folder = Path(pipe) / "queue" / state
            if not folder.is_dir():
                continue
            paths = sorted(folder.glob("*.json"))
            if state == "drafting":          # drafting also keeps one folder per worker lane
                paths += sorted(folder.glob("*/*.json"))
            for p in paths:
                try:
                    rec = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    problems.append(f"{p.stem} could not be read, so it was not checked for a wait on a replaced task")
                    continue
                deps = rec.get("dependsOn") if isinstance(rec, dict) else None
                if not isinstance(deps, list):
                    continue
                hit = [dep for dep in deps if dep in replaced]          # exact ids only
                if not hit:
                    continue
                old = ",".join(hit)
                new_deps: list[str] = []
                for dep in deps:
                    value = new_id if dep in replaced else dep
                    if value == new_id and new_id in new_deps:
                        continue
                    new_deps.append(value)
                history = rec.get("history") if isinstance(rec.get("history"), list) else []
                history.append({"at": stamp, "stage": "redirect", "detail": {"old": old, "new": new_id, "item": item_id}})
                rec["dependsOn"] = new_deps
                rec["history"] = history
                try:
                    _write_record(p, rec)
                except (OSError, ValueError) as e:
                    problems.append(f"{p.stem} still waiting on archived {old} (its redirect to {new_id} was not written: {e})")
                    continue
                moved.append({"id": p.stem, "old": old, "new": new_id})
    return moved, problems


def _piece_tasks(project: dict, rec: dict, unbuilt: list[str]) -> list[tuple[str, str]]:
    """(title, text) for each unbuilt hub piece, read from the piece records in the project's queue; a piece record that is gone is refused."""
    out = []
    for sid in unbuilt:
        _st, pr = status.find_task(project["pipelineDir"], sid, exact=True)
        if not pr:
            raise FilingError(f"the record of unbuilt piece {sid} is gone, so its text cannot be copied: file this item again by hand")
        text = str(((pr.get("promptContext") or {}).get("rawText")) or "").strip()
        if not text:
            raise FilingError(f"unbuilt piece {sid} has no task text to copy")
        out.append((str(pr.get("title") or sid), text))
    return out


def refile_lost(slug: str, item_id: str, root: Path | None = None, piece: str | None = None) -> dict:
    """Refile the unbuilt remainder of a lost-work item or piece. Returns {id, piece, refiledFrom, tasksCreated: [task ids]}."""
    entries, it = filing._item(slug, item_id, root)
    if it["ticked"]:
        raise FilingError(f"{item_id} is already done")
    entry, key = _target(it, item_id, piece)
    if entry["ticked"]:
        raise FilingError(f"{key} is already done")
    old = entry["meta"].get("task")
    if not old:
        raise FilingError(f"{key} was never filed: press File instead")
    if old in [x for x in (entry["meta"].get("refiled-from") or "").split(",") if x]:
        raise FilingError(f"{key}: task {old} was already refiled")
    replaced = _replaced_ids(entry)                   # collected before filing: the ids this refile replaces
    project, state, rec = _project_of(slug, entry, root)
    if project is None:
        raise FilingError(f"{key}: task {old} is in no registered pipeline, so it cannot be refiled from here")
    lost = status._lost_work(state or "", rec, project["pipelineDir"])
    if lost is None:
        raise FilingError(f"{key}: task {old} is not lost work (state {state}); only work that was retired or archived unmerged is refiled")
    raised = f"feature-forge:{slug}/{key} refile of lost work {old}"
    note = f"REFILED from Feature Forge (lost work): the earlier task {old} was retired or archived without a merge ({lost['reason']})."
    # The new task goes to the repo the item's or piece's own text names; the lost one may sit in the wrong pipeline (filed there before
    # 2026-12-21). With no name in the text it stays where the lost one was. The old records are still read from where they are.
    own = (entry.get("repo") or filing.named_repo(entry.get("body") or "")) if piece is not None else None
    named = own or filing._item_repo_line(it)
    dest = filing.project_for(named) if named else project
    by_id = {i["id"]: i for i in checklist.items(entries)}
    dep_tasks = filing._item_dep_tasks(by_id, item_id, it)     # the first new task waits for what a normal File waits for
    premium = it["meta"].get("premium") == "true"
    if lost["unbuilt"]:
        jobs = [(f"Refile: {title}", text) for title, text in _piece_tasks(project, rec, lost["unbuilt"])]
    else:
        jobs = [(f"Refile: {key} {entry['title']}", filing.record_text(slug, item_id, root, piece))]
    created: list[str] = []
    problems: list[str] = []
    waits = dep_tasks
    for title, text in jobs:
        try:
            task = filing._queue_task(dest, title[:200], note + "\n\n" + text, raised, waits, feature_slug=slug)
        except FilingError as e:
            if not waits:
                raise
            problems.append(f"{item_id}: the wait for {', '.join(waits)} could not be applied to the new task {title} ({e}); nothing after it was queued")
            break
        created.append(task)
        waits = [task]
    if not created:
        return {"id": item_id, "piece": piece, "refiledFrom": old, "tasksCreated": [], "redirected": [], "message": " ".join(problems)}
    if premium:
        for task in created:
            try:
                filing._post(f"/api/task-anywhere/{task}/premium-priority?project={dest['repoRoot']}", {"enabled": True, "by": "operator-ui"})
            except FilingError as e:
                problems.append(f"{item_id}: the premium mark could not be applied to the new task {task} ({e})")
    meta = {
        "task": created[-1],                              # the line follows the last new task: the remainder is done when it merges
        "refiled": ",".join(created),
        "refiled-from": ",".join([x for x in (entry["meta"].get("refiled-from") or "").split(",") if x] + [old]),
        "filed": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "pipeline": filing.format_pipeline_stamp(dest["label"]),
    }
    if piece is None:
        it["meta"].update(meta)
    else:
        if named:
            meta["repo"] = named                          # the piece's recorded repo is where its task is looked for
        checklist.update_piece(it, piece, meta)
    it["dirty"] = True
    filing._write_entries(slug, entries, root)
    moved, redirect_problems = _redirect_followers(replaced, created[-1], item_id, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    problems += redirect_problems
    out = {"id": item_id, "piece": piece, "refiledFrom": old, "tasksCreated": created, "redirected": moved}
    if problems:
        out["message"] = " ".join(problems)
    return out
