"""FF-5 Courtesy star: star GitHub repos we use or adapt.

When an adopt-or-build answer is recorded (or a later 'we used repo X' record) and the result is 'use' or 'adapt',
star that GitHub repo once with the owner's gh credentials. The starred result is persisted on the case so it
is never repeated, and the prior-art panel shows a 'starred' chip.

Starring only: never fork, follow, open issues or comment. A failure (no gh auth, repo gone) is recorded on the
case as starError and shown in the panel -- never retried in a loop.

Trigger: the owner's record answer action (the POST route). No timer, no poll, no sleep loop.
"""
from __future__ import annotations

import datetime
import json
import subprocess
from pathlib import Path


GITHUB_URL_RE = ("github.com",)
ANSWER_STARS = ("use", "adapt")


def parse_repo(url: str | None) -> tuple[str, str] | None:
    """Return (owner, repo) from a GitHub URL, or None if not a GitHub repo.

    Accepts https://github.com/<owner>/<repo>, git@github.com:<owner>/<repo>, and the bare <owner>/<repo> form.
    Rejects anything else (non-github hosts, subpaths).
    """
    if not url:
        return None
    url = url.strip().rstrip("/")
    if url.startswith("https://github.com/"):
        url = url[len("https://github.com/"):]
    elif url.startswith("http://github.com/"):
        url = url[len("http://github.com/"):]
    elif url.startswith("git@github.com:"):
        url = url[len("git@github.com:"):]
    # bare owner/repo is also valid
    # Strip .git suffix
    if url.endswith(".git"):
        url = url[:-4]
    # Must be exactly owner/repo with nothing after
    parts = url.split("/")
    if len(parts) != 2:
        return None
    owner, repo = parts
    if not owner or not repo:
        return None
    # Only alphanumeric, hyphens, underscores, dots
    import re
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", owner) or not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", repo):
        return None
    return (owner, repo)


def star_repo(runner, owner: str, repo: str) -> dict:
    """Call `gh api -X PUT /user/starred/<owner>/<repo>` via the injected runner.

    runner is a callable: runner(argv: list[str]) -> {"exitCode": int, "stderr": str}.
    Returns {"starredAt": ISO str} on success or {"starError": str} on failure.
    """
    argv = ["gh", "api", "-X", "PUT", f"/user/starred/{owner}/{repo}", "--jq", "."]
    try:
        result = runner(argv)
    except Exception as exc:  # noqa: BLE001 - gh invocation failure
        return {"starError": f"gh invocation failed: {exc}"}
    if result.get("exitCode", 0) != 0:
        stderr = (result.get("stderr") or "").strip()
        if "authentication" in stderr.lower() or "401" in stderr:
            return {"starError": "gh not authenticated"}
        if "404" in stderr or "not found" in stderr.lower():
            return {"starError": "repo not found"}
        return {"starError": f"gh failed: {stderr or 'non-zero exit'}"}
    return {"starredAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}


def _already_starred(feature_dir: Path, owner: str, repo: str) -> bool:
    """Return True if any case for this feature already starred this repo."""
    cases_file = feature_dir / "adopt-cases.jsonl"
    if not cases_file.is_file():
        return False
    for line in cases_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            case = json.loads(line)
        except ValueError:
            continue
        if case.get("starredAt") and parse_repo(case.get("url")) == (owner, repo):
            return True
    return False


def courtesy_star(feature_dir, case: dict, runner) -> dict:
    """Star the repo for this case if appropriate. Returns the update dict written to the case.

    Only stars for 'use' or 'adapt' answers. Skips if already starred or starred-at-error.
    Skips if any other case for this feature already starred the same repo (dedupe).
    Writes starredAt or starError onto the case in adopt-cases.jsonl.
    """
    fdir = Path(feature_dir)
    answer = case.get("answer")
    label = case.get("label")
    # Only star on use/adapt answers
    if answer not in ("adopt",) or label not in ANSWER_STARS:
        return {}
    url = case.get("url")
    parsed = parse_repo(url)
    if parsed is None:
        return {}
    owner, repo = parsed
    # Skip if this case already has a result
    if case.get("starredAt") or case.get("starError"):
        return {}
    # Dedupe: another case already starred this repo
    if _already_starred(fdir, owner, repo):
        return {}
    result = star_repo(runner, owner, repo)
    # Persist the result onto the case in adopt-cases.jsonl
    _write_star_result(fdir, case, result)
    return result


def _write_star_result(feature_dir: Path, case: dict, result: dict) -> None:
    """Overwrite the matching line in adopt-cases.jsonl with the starred result."""
    fdir = Path(feature_dir)
    cases_file = fdir / "adopt-cases.jsonl"
    if not cases_file.is_file():
        return
    url = case.get("url") or case.get("name") or ""
    lines = cases_file.read_text(encoding="utf-8").splitlines()
    new_lines = []
    updated = False
    for line in lines:
        if not line.strip():
            new_lines.append(line)
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            new_lines.append(line)
            continue
        if (obj.get("url") or obj.get("name") or "") == url and obj.get("slug") == case.get("slug"):
            obj.update(result)
            new_lines.append(json.dumps(obj, sort_keys=True))
            updated = True
        else:
            new_lines.append(line)
    if updated:
        cases_file.write_text("\n".join(new_lines) + ("\n" if new_lines else ""), encoding="utf-8")


def default_runner(argv: list[str]) -> dict:
    """Default gh runner: actually invoke gh via subprocess. Used in production."""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=30)  # noqa: S603 - gh is a trusted CLI
        return {"exitCode": proc.returncode, "stderr": proc.stderr}
    except subprocess.TimeoutExpired:
        return {"exitCode": -1, "stderr": "gh timed out"}
    except FileNotFoundError:
        return {"exitCode": -1, "stderr": "gh not found"}
