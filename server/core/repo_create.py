"""Creating a new repo for a feature, the steps the owner confirms with the Create repo button. Standard library only.

plan(name) lists the steps without doing anything. create(name) does them in order and stops at the first failure:
 1. git init in <repos root>/<name> (skipped when it is already a repo) with a README and a first commit,
 2. a private GitHub repository <owner>/<name> through the gh CLI, with the first commit pushed (skipped when 'origin' exists),
 3. the Agent Manager registry entry (pool: true) in projects.json, after a dated backup of that file (skipped when listed),
 4. the repo's pipeline folder with its task-domains.json and queue folders (skipped when it exists);
 5. the wiki index of the new repo: the Agent Manager checkout writes it a codebase map (src/wiki-index/codebase-map.js). This step
    never stops the create: a command that is missing or fails is said in the step's result.
Every external command goes through the replaceable runner, so tests never touch git, GitHub or the real registry.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import filing, grill

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$")
QUEUE_DIRS = ("adhoc", "pending", "drafting", "review", "approved", "blocked", "needs-clarification", "awaiting-confirm", "coordinating", "done")
runner = subprocess.run           # tests replace this
_list_dir = os.listdir            # tests replace this (directory listing seam for unregistered_repos)
_unreg_cache = {}                 # root path -> ((root_mtime_ns, projects_mtime_ns), sorted names)


class RepoCreateError(RuntimeError):
    pass


def gh_owner() -> str:
    return os.environ.get("FEATUREFORGE_GH_OWNER", "Grimmethy")


def _check(name: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name) or name.endswith(".git"):
        raise RepoCreateError("a repo name is letters, digits, dots, dashes and underscores, starting with a letter or digit")
    return name


def _paths(name: str, repos: Path | None) -> dict:
    base = Path(repos) if repos is not None else grill.repos_root()
    return {"repo": base / name, "pipeline": base / f"{name}-pipeline"}


def _registered(name: str) -> bool:
    try:
        return any(name in (p.get("label"), Path(p.get("repoRoot", "")).name) for p in json.loads(filing.projects_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False


def _registered_names() -> set:
    """Every label and repo folder name in projects.json."""
    try:
        projects = json.loads(filing.projects_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()        # no readable projects.json means nothing is registered (same as _registered), not a 500
    names = set()
    for p in projects:
        for v in (p.get("label"), Path(p.get("repoRoot", "")).name):
            if v:
                names.add(v)
    return names


def unregistered_repos(root) -> list[str]:
    """Sorted names under root that are not registered and do not match grill.SKIP_REPO.
    Memoised on the mtime_ns of root and projects.json, so an unchanged pair skips the listing.
    The key covers root's own entries and projects.json only, not the contents of nested directories."""
    key = str(root)
    stat_key = (os.stat(root).st_mtime_ns, os.stat(filing.projects_path()).st_mtime_ns)
    cached = _unreg_cache.get(key)
    if cached is not None and cached[0] == stat_key:
        return list(cached[1])
    registered = _registered_names()
    result = sorted(n for n in _list_dir(root) if n not in registered and not grill.SKIP_REPO.search(n))
    _unreg_cache[key] = (stat_key, result)
    return list(result)


VISIBILITIES = ("private", "public")


def _check_visibility(visibility) -> str:
    """'private' (the default) or 'public'; anything else is refused. A public repo is outward-facing, so it is never implied."""
    if visibility not in VISIBILITIES:
        raise RepoCreateError("visibility is 'private' or 'public'")
    return visibility


def build_create_args(name: str, visibility=None, *, owner: str, source, remote: str = "origin") -> list[str]:
    """The gh argv that creates <owner>/<name> from source and pushes it. Pure: no I/O and no environment reads.
    A missing visibility is private; anything other than 'private' or 'public' is refused."""
    _check(name)
    vis = _check_visibility("private" if visibility is None else visibility)
    return ["gh", "repo", "create", f"{owner}/{name}", f"--{vis}", "--source", str(source), "--remote", remote, "--push"]


def plan(name: str, repos: Path | None = None, visibility: str = "private") -> list[dict]:
    """The steps create() would take, each with what it will do and whether it is already done."""
    _check(name)
    _check_visibility(visibility)
    p = _paths(name, repos)
    has_origin = (p["repo"] / ".git").is_dir() and runner(["git", "-C", str(p["repo"]), "remote", "get-url", "origin"], capture_output=True, text=True).returncode == 0
    return [
        {"id": "git", "text": f"git init {p['repo']} with a README and a first commit", "done": (p["repo"] / ".git").is_dir()},
        {"id": "github", "text": f"create the {'PUBLIC' if visibility == 'public' else 'private'} GitHub repo {gh_owner()}/{name} and push the first commit" + (" (a public repo is only created after every commit address is a " + NOREPLY + " one)" if visibility == "public" else ""), "done": has_origin},
        {"id": "register", "text": f"add {name} to the Agent Manager project registry (pool: true) after a backup of {filing.projects_path()}", "done": _registered(name)},
        {"id": "pipeline", "text": f"create the pipeline folder {p['pipeline']} with its task-domains.json and queue folders", "done": (p["pipeline"] / "task-domains.json").is_file()},
        {"id": "index", "text": f"index {name} for the wiki links: a codebase map by the Agent Manager checkout", "done": False},
    ]


def _run(cmd: list[str], what: str) -> str:
    r = runner(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RepoCreateError(f"{what} failed: " + (r.stderr or r.stdout or "no output").strip()[:300])
    return r.stdout


def _do_git(name: str, p: dict) -> None:
    repo = p["repo"]
    repo.mkdir(parents=True, exist_ok=True)
    _run(["git", "init", "-q", "-b", "main", str(repo)], "git init")
    readme = repo / "README.md"
    if not readme.exists():
        readme.write_text(f"# {name}\n\nCreated by Feature Forge.\n", encoding="utf-8")
    _run(["git", "-C", str(repo), "add", "README.md"], "git add")
    _run(["git", "-C", str(repo), "commit", "-q", "-m", "Initial commit"], "git commit")


NOREPLY = "@users.noreply.github.com"


def _check_public_emails(p: dict) -> None:
    """A public repo shows every commit's author and committer address to the world, so before the push each one must be a GitHub
    users.noreply address; a personal one stops the step and is named (the commits stay as they are: the owner fixes the address)."""
    out = _run(["git", "-C", str(p["repo"]), "log", "--format=%ae%n%ce"], "reading the commit addresses")
    bad = sorted({e.strip() for e in out.splitlines() if e.strip() and not e.strip().lower().endswith(NOREPLY)})
    if bad:
        raise RepoCreateError("the public repo was not created: these commit addresses are not " + NOREPLY + " addresses: " + ", ".join(bad)
                              + ". Set git config user.email to the noreply address, rewrite the commit, then create the repo again.")


def _do_github(name: str, p: dict, visibility: str = "private") -> None:
    if visibility == "public":
        _check_public_emails(p)
    _run(build_create_args(name, visibility, owner=gh_owner(), source=p["repo"]), "creating the GitHub repo")


def _do_register(name: str, p: dict) -> None:
    path = filing.projects_path()
    try:
        projects = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RepoCreateError(f"cannot read the project registry {path}: {e}")
    shutil.copy2(path, path.with_name(path.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S") + "-before-" + name))
    projects.append({"repoRoot": str(p["repo"]), "pipelineDir": str(p["pipeline"]), "domainsPath": str(p["pipeline"] / "task-domains.json"),
                     "label": name, "pool": True})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(projects, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _do_pipeline(name: str, p: dict) -> None:
    template = filing.AM_CORE / "task-domains.json"
    if not template.is_file():
        raise RepoCreateError(f"no task-domains.json template at {template}")
    for q in QUEUE_DIRS:
        (p["pipeline"] / "queue" / q).mkdir(parents=True, exist_ok=True)
    shutil.copy2(template, p["pipeline"] / "task-domains.json")


INDEX_TIMEOUT_S = 600   # one local model call per file of a new repo, behind whatever holds the GPU


def _do_index(p: dict) -> str:
    """Run the Agent Manager map writer for the new repo and say what came of it. It never raises."""
    command = filing.AM_CORE / "src" / "wiki-index" / "codebase-map.js"
    if not command.is_file():
        return f"not indexed: no map writer at {command}"
    try:
        r = runner(["node", str(command), str(p["repo"]), "--pipeline-dir", str(p["pipeline"])], capture_output=True, text=True, timeout=INDEX_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        return f"not indexed: the map writer did not run: {e}"[:300]
    try:
        said = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = {}
    said = said if isinstance(said, dict) else {}
    if r.returncode != 0:
        return "not indexed: " + str(said.get("reason") or (r.stderr or r.stdout or "no output").strip())[:300]
    if not said.get("written"):
        return "skipped: " + str(said.get("reason") or "nothing to write")[:300]
    return "done" if said.get("mode") == "on" else "done (dry run: nothing was published)"


STEPS = {"git": _do_git, "github": _do_github, "register": _do_register, "pipeline": _do_pipeline}


def create(name: str, repos: Path | None = None, visibility: str = "private") -> list[dict]:
    """Run every step that is not already done. Returns the steps with 'result' (done, skipped) and stops with RepoCreateError on a failure."""
    steps = plan(name, repos, visibility)
    p = _paths(name, repos)
    for s in steps:
        if s["id"] == "index":
            s["result"] = _do_index(p)
            continue
        if s["done"]:
            s["result"] = "skipped (already done)"
            continue
        STEPS[s["id"]](name, p, visibility) if s["id"] == "github" else STEPS[s["id"]](name, p)
        s["result"] = "done"
    return steps
