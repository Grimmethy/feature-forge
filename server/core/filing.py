"""Filing a checklist item into Agent Manager as a real task. Standard library only.

A filed item becomes one adhoc task in the target repo's pipeline (queue-adhoc-task.js, run with that project's pipeline
environment). Before filing, the item text is linted for polling language (setInterval, 'every 5 minutes', cron, sleep
loops): the owner's rule is triggers over polls, so a hit is a warning that must be accepted explicitly. Every filed task
carries the standard trigger clause. Dependencies between items become the task's dependsOn, so an item can only be filed
once the items it waits for are filed. The item then carries 'task:' and 'filed:' in its checklist comment and is locked.
Premium is a per-item flag: set at filing, or changed later through the dashboard's premium-priority route.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from . import checklist, grill, parallel_files, store
from .piece_repo import named_repo
from .piece_repo_lint import lint_piece_repo_mismatch
from .piece_size_lint import lint_sizes
from .piece_routing import route_pieces
from .readiness_checks import _readiness_warnings

AM_CORE = Path(os.environ.get("FEATUREFORGE_AM_CORE", "/media/model-cache/github/agent-manager"))
AM_URL = os.environ.get("FEATUREFORGE_AM_URL", "http://localhost:7420")
STANDARD_CLAUSE = ("Prefer a trigger over a poll or timer. If this change has to wait for something, wake on the event that changes the state (a file change, a task-state "
                   "event, a deadline trigger). If it waits for nothing, add no trigger, no watcher and no wake-up piece. Add no setInterval, no repeating timer and no sleep loop.")
PLAN_CAP = 3500
POLL_PATTERNS = (
    (r"\bset(Interval|Timeout)\b", "setInterval or setTimeout"),
    (r"\bpoll(s|ed|ing)?\b", "the word 'poll'"),
    (r"\bevery\s+\d+\s*(ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?|h|hours?)\b", "'every N <unit>'"),
    (r"\b(cron|crontab|periodic(ally)?|on a timer|timer loop|sleep loop|while true)\b", "a cron, timer or sleep loop"),
    (r"\bsleep\s*\(", "a sleep call"),
)
runner = subprocess.run           # tests replace this
_urlopen = urllib.request.urlopen


class FilingError(RuntimeError):
    pass


class AdoptConflict(FilingError):
    """The item already has a task (or is done): adopting would replace it."""


class NotRegisteredError(FilingError):
    """A repo name that matches no registered Agent Manager project. Carries only the repo name."""

    def __init__(self, repo: str):
        self.repo = repo
        super().__init__(f"{repo} is not a registered Agent Manager project (create it first)")


def projects_path() -> Path:
    return Path(os.environ.get("FEATUREFORGE_PROJECTS", str(AM_CORE / "projects.json")))


NEGATION = re.compile(r"\b(no|not|nothing|never|without|nor|instead of)\b|\bdon'?t\b", re.I)


def _negated(text: str, start: int) -> bool:
    """True when the match at `start` sits in a clause that negates it. A clause ends at . ; , ! ? or a newline."""
    clause_start = max((text.rfind(c, 0, start) for c in ".;,!?\n"), default=-1) + 1
    return NEGATION.search(text, clause_start, start) is not None


def size_warnings(slug: str, items: list[dict], root: Path | None = None) -> list[list[str]]:
    """One advisory size-warning list per {title, body} item, checked in the repo its 'Repo:' line names (else the feature's)."""
    if not items:
        return []
    default = grill.target_repo(slug, root)
    rows = []
    for it in items:
        m = re.search(r"^\s*repo:\s*([\w.-]+)", it["body"], re.M | re.I)
        repo_root = Path(default["path"]).parent / m.group(1) if m and default["path"] else default["path"]
        rows.append({"title": it["title"], "body": it["body"], "repoRoot": str(repo_root)})
    return lint_sizes(rows, AM_CORE)


def lint(text: str) -> list[str]:
    """Warnings for polling language in text (an item's title and body). The standard clause is not counted.
    A match negated in its own clause ('do not add a new sleep loop') is not a warning; an unnegated match elsewhere still is."""
    text = text.replace(STANDARD_CLAUSE, "")
    warnings = []
    for pat, label in POLL_PATTERNS:
        if any(not _negated(text, m.start()) for m in re.finditer(pat, text, re.I)):
            warnings.append(label)
    part = _files_prose(text)
    if part is not None:
        warnings.append(f"Files line part '{part}' is not a path: put the description on its own line")
    return warnings


# The Files line, read the same way as parseFiles in agent-manager src/next-step-check.js.
FILES_LINE = re.compile(r"^Files:\s*(.+)$", re.M | re.I)


def _files_prose(text: str) -> str | None:
    """The first part of an item's Files line that is not a path (it has a space, or neither a slash nor a file ending), else None."""
    m = FILES_LINE.search(text)
    if not m:
        return None
    raw = m.group(1).strip()
    if not raw or re.fullmatch(r"none[.,:;]*", raw, re.I):
        return None
    for seg in raw.split(","):
        part = re.sub(r"\(.*?\)", "", seg).replace("`", "")
        part = re.sub(r"[.,:;]+\s*$", "", part).strip()
        if part and (" " in part or not ("/" in part or re.search(r"\.[A-Za-z0-9]+$", part))):
            return part
    return None


def project_for(repo_name: str) -> dict:
    """The Agent Manager project registered for a repo name (by label or by the repo folder name)."""
    try:
        projects = json.loads(projects_path().read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise FilingError(f"cannot read the project registry {projects_path()}: {e}")
    for p in projects:
        if repo_name in (p.get("label"), Path(p.get("repoRoot", "")).name):
            if not (p.get("repoRoot") and p.get("pipelineDir") and p.get("domainsPath")):
                raise FilingError(f"project {repo_name} is registered without a pipeline")
            return p
    raise NotRegisteredError(repo_name)


OPEN_TASK_STATES = ("adhoc", "pending", "needs-clarification", "coordinating", "blocked")


def list_open_tasks(repo: str) -> list[dict]:
    # Open tasks in a registered repo's pipeline: {id, title, state} for each task file in the five open queue states.
    # An unregistered repo or one without a pipeline gives []; nothing is raised for it.
    try:
        pipeline = Path(project_for(repo)["pipelineDir"])
    except FilingError:
        return []
    out: list[dict] = []
    for state in OPEN_TASK_STATES:
        d = pipeline / "queue" / state
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rec = {}
            title = rec.get("title") if isinstance(rec, dict) else None
            out.append({"id": p.stem, "title": str(title or ""), "state": state})
    return out


def all_projects() -> list[dict]:
    """Every project in the registry, as stored (keys label, repoRoot, pipelineDir, domainsPath).
    The list-all counterpart of project_for; status._find_in_projects consumes it.
    An empty registry gives []. A missing, unreadable or non-list registry raises FilingError, as project_for does.
    Entries are returned as stored, with no pipeline check, so one half-registered project cannot hide the rest."""
    path = projects_path()
    try:
        projects = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise FilingError(f"cannot read the project registry {path}: {e}")
    if not isinstance(projects, list):
        raise FilingError(f"cannot read the project registry {path}: expected a list of projects")
    return [dict(p) for p in projects if isinstance(p, dict)]


def _item(slug: str, item_id: str, root: Path | None):
    entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    for it in checklist.items(entries):
        if it["id"] == item_id:
            return entries, it
    raise FilingError(f"no such item {item_id}")


def _plan_excerpt(slug: str, root) -> str:
    try:
        plan = store.read_file(slug, "plan.md", root).strip()
    except store.StoreError:
        plan = ""
    return plan[:PLAN_CAP] + ("\n[plan cut here]" if len(plan) > PLAN_CAP else "")


def record_text(slug: str, item_id: str, root: Path | None = None, piece_id: str | None = None) -> str:
    """The self-contained task text for an item, or for one of its pieces: the job, its place in the feature, the plan excerpt and the standard clause."""
    _, it = _item(slug, item_id, root)
    plan = _plan_excerpt(slug, root)
    if piece_id is not None:
        ps = checklist.pieces(it)
        piece = next((p for p in ps if p["id"] == piece_id), None)
        if piece is None:
            raise FilingError(f"no such piece {piece_id} in {item_id}")
        idx = ps.index(piece)
        repo = unit_repo(slug, it, piece, root)
        context = "\n".join(checklist.plain_body(it)).strip()
        parts = [f"{item_id}/{piece_id} of feature '{slug}': {piece['title']}", f"Repo: {repo}.",
                 piece["body"] or "(no further detail in the checklist piece)",
                 f"This piece is part of {item_id} ({it['title']})" + (f": {context}" if context else ".")]
        after_meta = piece["meta"].get("after", "").strip()
        if after_meta:
            after_labels = [a for a in after_meta.split() if a]
            if after_labels == ["none"]:
                pass
            else:
                peers = []
                for label in after_labels:
                    peer = next((p for p in ps if p["id"] == label), None)
                    if peer:
                        peers.append(f"{label} ({peer['title']})")
                if peers:
                    parts.append(f"This piece comes after {', '.join(peers)}.")
        elif idx:
            parts.append(f"This piece comes after {ps[idx - 1]['id']} ({ps[idx - 1]['title']}), which is this task's dependsOn.")
        if plan:
            parts.append("Feature plan (for context; do only this piece):\n" + plan)
        parts.append(STANDARD_CLAUSE)
        return "\n\n".join(parts)
    repo = unit_repo(slug, it, None, root)
    deps = [d for d in re.split(r"[,\s]+", it["meta"].get("deps", "")) if d]
    body = "\n".join(it["body"]).strip()
    parts = [f"{item_id} of feature '{slug}': {it['title']}", f"Repo: {repo}.", body or "(no further detail in the checklist item)"]
    if deps:
        parts.append(f"This item waits for: {', '.join(deps)} (their tasks are this task's dependsOn).")
    if plan:
        parts.append("Feature plan (for context; do only this item):\n" + plan)
    parts.append(STANDARD_CLAUSE)
    return "\n\n".join(parts)


def _write_entries(slug: str, entries, root):
    store.write_file(slug, "checklist.md", checklist.render(entries), root)


PIPELINE_STAMP_RE = re.compile(r"^pipeline:\s*(.+)$", re.MULTILINE)


def format_pipeline_stamp(label: str) -> str:
    """A pipeline stamp line: 'pipeline: <label>'. Used to record which pipeline a task was queued to."""
    return f"pipeline: {label}"


def parse_pipeline_stamp(stamp: str) -> str | None:
    """Extract the label from a pipeline stamp line, or None if it isn't one."""
    if not stamp or not isinstance(stamp, str):
        return None
    m = PIPELINE_STAMP_RE.match(stamp.strip())
    return m.group(1).strip() if m else None


def adopt_task(slug: str, item_id: str, task_id: str, root: Path | None = None) -> dict:
    """Link an item to a task that already exists in its repo's pipeline (any state), exactly as File records a new one, without writing a task record.
    Refused: a done or already filed item (AdoptConflict), an item with pieces, a task id that is not in that pipeline ('no such task')."""
    from . import status
    task_id = str(task_id or "").strip()
    if not task_id:
        raise FilingError("give the id of the existing task")
    entries, it = _item(slug, item_id, root)
    if it["ticked"]:
        raise AdoptConflict(f"{item_id} is already done")
    if checklist.is_locked(it):
        raise AdoptConflict(f"{item_id} is already filed as {it['meta'].get('task')}")
    if checklist.pieces(it):
        raise FilingError(f"{item_id} has pieces: adopt works on an item without pieces")
    item_repo = _item_repo_line(it)
    repo = item_repo or grill.target_repo(slug, root)["name"]
    if not repo:
        raise FilingError("choose the repo for this feature first")
    project = project_for(repo)
    state, rec = status.find_task(project["pipelineDir"], task_id, exact=True)
    if rec is None:
        raise FilingError(f"no such task {task_id} in the {project['label']} pipeline")
    it["meta"]["task"] = task_id
    it["meta"]["filed"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    it["meta"]["pipeline"] = format_pipeline_stamp(project["label"])
    it["meta"].pop("refused", None)
    it["dirty"] = True
    _write_entries(slug, entries, root)
    return {"id": item_id, "task": task_id, "state": state, "repo": repo, "adopted": True}


def set_flag(slug: str, item_id: str, flag: str, value: bool, root: Path | None = None) -> dict:
    """Set premium or cloud on an item. A filed item's cloud lane is fixed when it was filed, so only premium changes after filing."""
    if flag not in ("premium", "cloud"):
        raise FilingError("flag must be premium or cloud")
    entries, it = _item(slug, item_id, root)
    if it["ticked"]:
        raise FilingError(f"{item_id} is done")
    filed = checklist.is_locked(it)
    if filed and flag == "cloud":
        raise FilingError(f"{item_id} is already filed; its lane was fixed when it was filed")
    if filed:
        metas = [it["meta"]] if it["meta"].get("task") else [p["meta"] for p in checklist.pieces(it) if p["meta"].get("task") and not p["ticked"]]
        for meta in metas:
            task, project = meta["task"], project_for(filed_repo(slug, meta, root))
            _post(f"/api/task-anywhere/{task}/premium-priority?project={project['repoRoot']}", {"enabled": bool(value)})
    it["meta"][flag] = "true" if value else "false"
    it["dirty"] = True
    _write_entries(slug, entries, root)
    return {"id": item_id, "flag": flag, "value": bool(value)}


def _post(path: str, body: dict) -> dict:
    req = urllib.request.Request(AM_URL + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with _urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception as e:
        raise FilingError(f"Agent Manager did not accept {path}: {e}")


def _queue_task(project: dict, title: str, text: str, raised_from: str, dep_tasks: list[str], feature_slug: str | None = None) -> str:
    """Run the Agent Manager queue script in the project's pipeline environment; returns the new task id.
    `feature_slug` (the feature's folder name) is stamped on the task as featureSlug: the pipeline looks the feature's rank up by it at claim time
    (agent-manager src/feature-rank.js), so the rank itself is never stored on a task and a reorder needs no re-filing."""
    with tempfile.TemporaryDirectory() as tmp:
        pc = Path(tmp) / "pc.json"
        pc.write_text(json.dumps({"rawText": text, "raisedFrom": raised_from}), encoding="utf-8")
        cmd = ["node", str(AM_CORE / "src" / "queue-adhoc-task.js"), "--title", title, "--prompt-context-file", str(pc)]
        if dep_tasks:
            cmd += ["--depends-on", ",".join(dep_tasks)]
        if feature_slug:
            cmd += ["--feature-slug", feature_slug]
        env = dict(os.environ, AGENT_MANAGER_REPO_ROOT=project["repoRoot"], AGENT_MANAGER_PIPELINE_DIR=project["pipelineDir"],
                   AGENT_MANAGER_DOMAINS_PATH=project["domainsPath"])
        r = runner(cmd, capture_output=True, text=True, cwd=str(AM_CORE), env=env, timeout=120)
    if r.returncode != 0:
        raise FilingError("the task could not be queued: " + (r.stderr or r.stdout or "no output").strip()[:300])
    m = re.search(r"queued adhoc task:\s*(\S+\.json)", r.stdout)
    if not m:
        raise FilingError("the queue script printed no task file: " + r.stdout.strip()[:200])
    return Path(m.group(1)).stem


def _item_dep_tasks(by_id: dict, item_id: str, it: dict) -> list[str]:
    """The task ids an item waits for. A dependency with pieces counts through its LAST piece's task (pieces chain); one done by hand adds none."""
    out: list[str] = []
    for d in [d for d in re.split(r"[,\s]+", it["meta"].get("deps", "")) if d]:
        dep = by_id.get(d)
        if dep is None:
            raise FilingError(f"file {d} first: {item_id} waits for it")
        if dep["meta"].get("task"):
            out.append(dep["meta"]["task"])
            continue
        ps = checklist.pieces(dep)
        if ps:
            if any(not p["ticked"] and not p["meta"].get("task") for p in ps):
                raise FilingError(f"file {d} first: {item_id} waits for it")
            tasks = [p["meta"]["task"] for p in ps if p["meta"].get("task")]
            out.extend(tasks[-1:])
            continue
        if dep["ticked"] and dep["meta"].get("manual") == "true":
            continue                      # done by hand: nothing to wait for
        raise FilingError(f"file {d} first: {item_id} waits for it")
    return out


def _lint_for_filing(slug, todo, accept_lint, root, project) -> tuple[list, list[str]]:
    """Lint every piece before any write. Returns (pieces to file, warnings). Writes nothing."""
    from .piece_repo_lint import lint_inline_repo_title
    _inline = lint_inline_repo_title(todo)
    if _inline:
        raise FilingError("; ".join(_inline))
    # A piece that fails the lint is marked blocked and skipped; pieces that pass continue unchanged.
    blocked: set[str] = set()
    warnings: list[str] = []
    for p in todo:
        piece_warnings = lint(p["title"] + "\n" + p["body"])
        if piece_warnings and not accept_lint:
            blocked.add(p["id"])
            warnings.extend(f"{p['id']}: {w}" for w in piece_warnings)
    repo_line_warnings = lint_piece_repo_mismatch(
        [p for p in todo if p["id"] not in blocked],
        project.get("label") or Path(project["repoRoot"]).name,
        lambda piece, feature_repo: feature_repo,
    )
    if repo_line_warnings:
        warnings.extend(repo_line_warnings)
    readiness = _readiness_warnings(slug, todo, root)
    if readiness:
        warnings.extend(readiness)
    if blocked and not accept_lint:
        raise FilingError(
            "polling language in piece(s) " + ", ".join(sorted(blocked)) + ": "
            + " or ".join(w for w in warnings if any(w.startswith(b + ": ") for b in blocked))
            + "; reword to use a trigger, or accept the warning"
        )
    return [p for p in todo if p["id"] not in blocked], warnings


def _parallel_conflicts(p, todo, _deps_map) -> list[str]:
    """Warnings for each earlier piece that names the same file as this one and is not its dependency."""
    out: list[str] = []
    p_files = parallel_files.files_of("\n".join(p["body"]) if isinstance(p.get("body"), list) else (p["body"] or ""))
    for prev in todo[:todo.index(p)]:
        prev_files = parallel_files.files_of("\n".join(prev["body"]) if isinstance(prev.get("body"), list) else (prev["body"] or ""))
        if not p_files or not prev_files:
            continue
        if parallel_files.depends_transitively(p["id"], prev["id"], _deps_map):
            continue
        for shared in sorted(p_files & prev_files):
            out.append(f"{p['id']} and {prev['id']} both name {shared}; they can run in parallel and may conflict")
    return out


def _file_pieces(slug, entries, it, item_id, piece_id, accept_lint, root, project, dep_tasks, dep_repos: dict | None = None) -> dict:
    ps = checklist.pieces(it)
    todo = [p for p in ps if not p["ticked"] and not p["meta"].get("task")]
    if piece_id is not None:
        target = next((p for p in ps if p["id"] == piece_id), None)
        if target is None:
            raise FilingError(f"no such piece {piece_id} in {item_id}")
        if target not in todo:
            raise FilingError(f"{piece_id} is already {'done' if target['ticked'] else 'filed as ' + target['meta']['task']}")
        earlier = [p for p in todo if ps.index(p) < ps.index(target)]
        if earlier:
            raise FilingError(f"file {earlier[0]['id']} first: {piece_id} comes after it")
        todo = [target]
    if not todo:
        raise FilingError(f"{item_id} has no unfiled pieces")
    todo, warnings = _lint_for_filing(slug, todo, accept_lint, root, project)
    # Route each piece to its target repo. Pieces with no override inherit
    # the feature repo; pieces whose target differs from the feature repo get
    # that repo's header line prepended into the queued text.
    feature_repo = grill.target_repo(slug, root)["name"]

    def _repo_known(name: str) -> bool:
        try:
            project_for(name)
            return True
        except NotRegisteredError:
            return False

    for p in todo:
        p["repo"] = unit_repo(slug, it, p, root)
    routed = route_pieces(todo, feature_repo, _repo_known)
    for r in routed:
        if r["status"] == "blocked":
            raise FilingError(r["message"])
    for p, sized in zip(todo, size_warnings(slug, [{"title": p["title"], "body": p["body"]} for p in todo], root)):
        warnings.extend(f"{p['id']}: {w}" for w in sized)
    premium = it["meta"].get("premium") == "true"
    out = {"id": item_id, "pieces": [], "premium": premium, "warnings": warnings}
    _deps_map: dict[str, set[str]] = {}
    for _q in checklist.pieces(it):
        _after = _q["meta"].get("after", "").strip()
        if _after and _after != "none":
            _deps_map[_q["id"]] = {a for a in _after.split() if a}
    for p in todo:
        after_meta = p["meta"].get("after", "").strip()
        if after_meta:
            after_labels = [a for a in after_meta.split() if a]
            if after_labels == ["none"]:
                deps = list(dep_tasks)
            else:
                deps = []
                now = checklist.pieces(it)                              # re-read: pieces filed a moment ago carry their task ids now
                for label in after_labels:
                    peer = next((q for q in now if q["id"] == label), None)
                    if peer is None:
                        raise FilingError(f"piece {label} in {item_id}/{p['id']} refers to an unknown piece")
                    if not peer["meta"].get("task"):
                        raise FilingError(f"piece {label} in {item_id}/{p['id']} has no task yet: file it first")
                    deps.append(peer["meta"]["task"])
        else:
            now = checklist.pieces(it)                              # re-read: the pieces filed a moment ago carry their task ids now
            before = now[:[q["id"] for q in now].index(p["id"])]
            prev = next((q["meta"]["task"] for q in reversed(before) if q["meta"].get("task")), None)
            if prev:
                deps = [prev]                                       # pieces chain: each waits for the one before it
            elif before:
                deps = []                                           # earlier pieces were done by hand: nothing to wait for
            else:
                deps = list(dep_tasks)                              # the first piece waits for what the step waits for
        warnings.extend(_parallel_conflicts(p, todo, _deps_map))
        _target = next(r for r in routed if r["piece"]["id"] == p["id"])
        _repo_of = {**(dep_repos or {}), **{q["meta"]["task"]: q["meta"].get("repo") for q in checklist.pieces(it) if q["meta"].get("task")}}
        from .foreign_deps import filter_foreign_deps
        deps, _dep_warnings = filter_foreign_deps([(t, _repo_of.get(t)) for t in deps], _target["targetRepo"], f"{item_id}/{p['id']}")
        warnings.extend(_dep_warnings)
        target_project = project_for(_target["targetRepo"])
        text = record_text(slug, item_id, root, p["id"])
        try:
            task = _queue_task(target_project, f"{item_id}/{p['id']} {p['title']}", text, f"feature-forge:{slug}/{item_id}/{p['id']}", deps, feature_slug=slug)
        except FilingError as e:
            raise FilingError(f"{e} (filed so far: {', '.join(x['task'] for x in out['pieces']) or 'nothing'})")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        checklist.update_piece(it, p["id"], {"task": task, "filed": stamp, "repo": _target["targetRepo"]})
        it["meta"].setdefault("filed", stamp)                   # the first piece filed locks the item
        it["meta"]["pipeline"] = format_pipeline_stamp(target_project["label"])
        it["dirty"] = True
        _write_entries(slug, entries, root)                     # each task exists now: record it before anything else can fail
        entry = {"piece": p["id"], "status": "filed", "repo": _target["targetRepo"], "task": task}
        if premium:
            try:
                _post(f"/api/task-anywhere/{task}/premium-priority?project={target_project['repoRoot']}", {"enabled": True, "by": "operator-ui"})
            except FilingError as e:
                entry["premiumError"] = str(e)
        out["pieces"].append(entry)
    out["task"] = out["pieces"][-1]["task"]
    return out


def _item_repo_line(item: dict) -> str | None:
    """The repo the item's own text names (its Repo line or Repo sentence), or None so the caller falls back to the feature repo.
    Sub-pieces and their text are not read: each piece names its own."""
    body = item.get("body") or []
    if isinstance(body, str):
        body = body.splitlines()
    return named_repo(checklist.plain_body({"body": body}))


def unit_repo(slug: str, item: dict, piece: dict | None = None, root: Path | None = None) -> str:
    """The repo a unit is filed into: the piece's own Repo line, else the item's, else the feature's."""
    own = (piece.get("repo") or named_repo(piece.get("body") or "")) if piece is not None else None
    return own or _item_repo_line(item) or grill.target_repo(slug, root)["name"]


def filed_repo(slug: str, meta: dict, root: Path | None = None) -> str:
    """The repo an already filed task went to: what filing recorded (a piece's 'repo', the pipeline stamp), else the feature's repo."""
    stamp = (meta.get("pipeline") or "").strip()                      # read back from the file it is the bare label
    return meta.get("repo") or parse_pipeline_stamp(stamp) or stamp or grill.target_repo(slug, root)["name"]


def open_foreign_prereqs(slug: str, by_id: dict, it: dict, piece: dict | None = None, root: Path | None = None) -> list[dict]:
    """The dependencies of a unit that live in ANOTHER repo and are not merged yet: [{item, repo, state}]. A same-repo dependency, a dependency whose repo is
    unknown, a ticked one and one that carries merged: never appear. Read-only; never raises (a lookup that fails holds nothing, as before)."""
    out: list[dict] = []
    try:
        own = (unit_repo(slug, it, piece, root) or "").strip().lower()
        if not own:
            return out
        for d in [d for d in re.split(r"[,\s]+", it["meta"].get("deps", "")) if d]:
            dep = by_id.get(d)
            if dep is None or dep["ticked"] or dep["meta"].get("merged"):
                continue
            ps = checklist.pieces(dep)
            if ps:
                units = [(p, unit_repo(slug, dep, p, root)) for p in ps if not p["ticked"] and not p["meta"].get("merged")]
            else:
                units = [(dep, unit_repo(slug, dep, None, root))]
            for u, repo in units:
                repo = (repo or "").strip().lower()
                if not repo or repo == own:
                    continue
                state = "filed, not merged" if u["meta"].get("task") else "not filed"
                out.append({"item": d if u is dep else f"{d}/{u['id']}", "repo": repo, "state": state})
    except Exception:
        return []
    return out


def waits_line(holds: list[dict]) -> str:
    """One short wrapping line for an item's row: what it waits for (item, repo, state)."""
    return "; ".join(f"waits for {h['item']} in {h['repo']}: {h['state']}" for h in holds)


_REFUSED_REPO_RE = re.compile(r"refused:\s*(.*?)\s+is not a registered Agent Manager project")
_ITEM_KEY_RE = re.compile(r"(?<![\w/-])FF-\d+(?![\w/-])")
_OWNER_NOTE_MARK = "OWNER: not filed automatically"


def reevaluate_refusals(checklist_text: str, notes_text: str, new_repo: str, old_repo: str | None = None):
    """Clear the refusals that a repo change has made stale. Pure: no file I/O.

    A checklist line is cleared only when it reads 'refused: <repo> is not a registered Agent Manager project' and <repo> equals
    new_repo (or old_repo when given). Every other line, including a refusal for another repo or one whose name only contains
    new_repo, is kept byte-for-byte. For each cleared item, its 'OWNER: not filed automatically' note (same item key as a whole
    token) is removed from the notes. Each cleared checklist line and each removed owner line is kept in the notes as
    'ARCHIVED <iso>: <original line>'. Returns (new_checklist, new_notes, cleared_count), where cleared_count counts cleared
    checklist lines only.
    """
    from datetime import datetime, timezone

    targets = {new_repo} | ({old_repo} if old_repo else set())
    kept_checklist: list[str] = []
    cleared: list[str] = []
    cleared_keys: list[str] = []
    for line in checklist_text.splitlines(keepends=True):
        m = _REFUSED_REPO_RE.search(line)
        key = _ITEM_KEY_RE.search(line)
        if m and key and m.group(1) in targets:
            cleared.append(line)
            cleared_keys.append(key.group(0))
        else:
            kept_checklist.append(line)
    if not cleared:
        return checklist_text, notes_text, 0

    ts = datetime.now(timezone.utc).isoformat()
    key_patterns = [re.compile(r"(?<![\w/-])" + re.escape(k) + r"(?![\w/-])") for k in cleared_keys]
    kept_notes: list[str] = []
    owner_lines: list[str] = []
    for note in notes_text.splitlines(keepends=True):
        if _OWNER_NOTE_MARK in note and any(p.search(note) for p in key_patterns):
            owner_lines.append(note)
        else:
            kept_notes.append(note)
    base = "".join(kept_notes)
    if base and not base.endswith("\n"):
        base += "\n"
    archived = [f"ARCHIVED {ts}: {line.rstrip(chr(13) + chr(10))}\n" for line in cleared + owner_lines]
    return "".join(kept_checklist), base + "".join(archived), len(cleared)


_FILE_LOCKS: dict = {}
_FILE_LOCKS_GUARD = threading.Lock()


def file_item(slug: str, item_id: str, accept_lint: bool = False, root: Path | None = None, piece: str | None = None) -> dict:
    """One File at a time per item: a second call (a double tap, a retry after a slow answer, file-next racing a click) waits for the first, then reads the
    checklist again and finds the item already filed, so it can never queue a second task record for the same item."""
    key = (str(Path(root).resolve()) if root is not None else str(store.DEFAULT_ROOT), slug, item_id)
    with _FILE_LOCKS_GUARD:
        lock = _FILE_LOCKS.setdefault(key, threading.Lock())
    with lock:
        return _file_item_locked(slug, item_id, accept_lint, root, piece)


_FILE_FIRST_RE = re.compile(r"^file (\S+) first:")


def file_item_with_deps(slug: str, item_id: str, accept_lint: bool = False, root: Path | None = None, piece: str | None = None) -> dict:
    """File an item and, one at a time, whatever it is refused for ('file FF-x first: ...'): the dependency is filed first, then the item. The result is
    file_item's result for the item asked for, plus 'alsoFiled': the results of the dependencies filed on the way, in the order they were filed.
    A dependency that cannot be filed raises its own error (nothing after it is tried); an item is never visited twice, so a cycle ends in the refusal."""
    also: list[dict] = []
    seen = {item_id}

    def go(iid: str, pc: str | None) -> dict:
        while True:
            try:
                return file_item(slug, iid, accept_lint, root, pc)
            except FilingError as e:
                m = _FILE_FIRST_RE.match(str(e))
                if not m:
                    raise
                dep = m.group(1)
                if re.fullmatch(r"FF-\d+", dep):
                    if dep in seen:
                        raise
                    seen.add(dep)
                    also.append(go(dep, None))
                else:                                       # an earlier piece of this same item
                    key = f"{iid}/{dep}"
                    if key in seen:
                        raise
                    seen.add(key)
                    also.append(file_item(slug, iid, accept_lint, root, dep))

    out = go(item_id, piece)
    out["alsoFiled"] = also
    return out


def _file_item_locked(slug: str, item_id: str, accept_lint: bool = False, root: Path | None = None, piece: str | None = None) -> dict:
    """File an item as Agent Manager tasks. An item without pieces is one task; an item with pieces files each unfiled piece as its own task,
    in order, each waiting for the one before (or just one piece when `piece` names it). Returns {id, task, premium, warnings} plus a `pieces`
    list with one entry per piece, each holding status (filed/blocked/failed) and target repo.

    For an item with no pieces, its own Repo line (if any) is honoured: the item is filed into that repo's pipeline instead of the feature's.
    An item with pieces continues to route per-piece (the item-level Repo line is ignored in that case).
    """
    entries, it = _item(slug, item_id, root)
    if it["ticked"]:
        raise FilingError(f"{item_id} is already done")
    has_pieces = bool(checklist.pieces(it))
    if checklist.is_locked(it) and not has_pieces:
        raise FilingError(f"{item_id} is already filed as {it['meta'].get('task')}")
    if piece is not None and not has_pieces:
        raise FilingError(f"{item_id} has no pieces")
    # For an item with no pieces, check its own Repo line first. If present,
    # use that repo (and let project_for raise NotRegisteredError if unknown);
    # otherwise fall back to the feature repo (existing behaviour).
    item_repo = _item_repo_line(it) if not has_pieces else None            # pieces are routed one by one in _file_pieces
    feature_repo = grill.target_repo(slug, root)["name"]
    if not feature_repo:
        raise FilingError("choose the repo for this feature first")
    if item_repo is not None:
        project = project_for(item_repo)
    else:
        project = project_for(feature_repo)
    by_id = {i["id"]: i for i in checklist.items(entries)}
    dep_tasks = _item_dep_tasks(by_id, item_id, it)
    if it["meta"].pop("refused", None) is not None:       # written back only by the write that records the new task
        it["dirty"] = True
    dep_repos: dict = {}
    for _i in checklist.items(entries):
        for _q in (checklist.pieces(_i) or [_i]):
            if _q["meta"].get("task"):
                dep_repos[_q["meta"]["task"]] = filed_repo(slug, _q["meta"], root)
    if has_pieces:
        return _file_pieces(slug, entries, it, item_id, piece, accept_lint, root, project, dep_tasks, dep_repos)
    warnings = lint(it["title"] + "\n" + "\n".join(it["body"]))
    if warnings and not accept_lint:
        raise FilingError("polling language in this item (" + ", ".join(warnings) + "): reword it to use a trigger, or accept the warning")
    from .foreign_deps import filter_foreign_deps
    _kept, _dep_warnings = filter_foreign_deps([(t, dep_repos.get(t)) for t in dep_tasks], item_repo or feature_repo, item_id)
    warnings.extend(_dep_warnings)
    for _h in open_foreign_prereqs(slug, by_id, it, None, root):
        warnings.append(f"the prerequisite {_h['item']} in {_h['repo']} is not merged and the task will not wait for it")
    warnings.extend(size_warnings(slug, [{"title": it["title"], "body": "\n".join(it["body"])}], root)[0])
    task = _queue_task(project, f"{item_id} {it['title']}", record_text(slug, item_id, root), f"feature-forge:{slug}/{item_id}", _kept, feature_slug=slug)
    premium = it["meta"].get("premium") == "true"
    it["meta"]["task"] = task
    it["meta"]["filed"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    it["meta"]["pipeline"] = format_pipeline_stamp(project["label"])
    it["dirty"] = True
    _write_entries(slug, entries, root)                  # the task exists now: record it before anything else can fail
    out = {"id": item_id, "task": task, "premium": premium, "warnings": warnings, "repo": item_repo or feature_repo}
    if premium:
        try:
            _post(f"/api/task-anywhere/{task}/premium-priority?project={project['repoRoot']}", {"enabled": True, "by": "operator-ui"})
        except FilingError as e:
            out["premiumError"] = str(e)
    return out
