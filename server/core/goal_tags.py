"""Goal tags of a feature: one `goals:` header line under the title of features/<slug>/request.md.

    goals: G-2, G-4 (proposed)     tags proposed by a pass (e.g. the pipeline-ops goal-tag backfill)
    goals: G-2, G-4                tags the owner set

The allowed ids are the `**G-n ` headings of the ceo skill page. The path comes from the FEATUREFORGE_CEO_SKILL
setting, default ~/.claude/skills/ceo/SKILL.md, and the page is read on every call: no cache, no timer.
A write replaces or inserts that one line only, keeping every other byte of the file (CRLF included), and saves
through store.write_file, so a .history/ copy is kept. Nothing is written when a check fails.
GET /api/features/<slug>/goals and POST /api/features/<slug>/goals in server/app.py are thin wrappers over
get_goals and set_goals.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from server.core import store

DEFAULT_SKILL_PATH = "~/.claude/skills/ceo/SKILL.md"
GOAL_HEADING = re.compile(r"^\*\*(G-\d+) ")
GOALS_LINE = re.compile(r"^goals:[ \t]*(.*?)[ \t]*$", re.I)
PROPOSED = "(proposed)"
BY_VALUES = ("owner", "proposed")
TAG_RE = re.compile(r"^G-\d+$")
log = logging.getLogger(__name__)
_logged: set = set()            # (slug, line) already reported: one bad line is one finding, not one per read


class GoalPageError(ValueError):
    """The ceo skill page cannot be read or lists no goals (400)."""


class UnknownGoalError(ValueError):
    """A tag is not a goal on the ceo skill page (400)."""


class OwnerSetError(Exception):
    """A proposed write over tags the owner set (409)."""


def skill_page_path() -> Path:
    """The ceo skill page: FEATUREFORGE_CEO_SKILL (or FF_CEO_SKILL_PATH), else ~/.claude/skills/ceo/SKILL.md. Read on every call."""
    raw = ((os.environ.get("FEATUREFORGE_CEO_SKILL") or "").strip() or (os.environ.get("FF_CEO_SKILL_PATH") or "").strip()
           or DEFAULT_SKILL_PATH)
    return Path(os.path.expanduser(raw))


def allowed_goal_ids(path: Path | None = None) -> list[str]:
    """The G-n ids of the `**G-n ` headings on the page, in page order. Raises GoalPageError when it cannot be read or has none."""
    path = Path(path) if path is not None else skill_page_path()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise GoalPageError(f"cannot read the goals page {path}: {e.__class__.__name__}") from None
    ids: list[str] = []
    for line in text.splitlines():
        m = GOAL_HEADING.match(line.strip())
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    if not ids:
        raise GoalPageError(f"the goals page {path} lists no goals (no '**G-n ' headings)")
    return ids


def seed_instruction(path: Path | None = None) -> str:
    """The Grill seed line: propose goal tags with a one-line reason citing the ceo skill, or say in one line why not."""
    try:
        ids = allowed_goal_ids(path)
    except GoalPageError:
        return "No goal tags proposed: the ceo skill page was not found or lists no goals."
    return ("Goal tags: propose goal tags for this entry from the ceo skill (" + ", ".join(ids) + "): name each as `G-n` with a one-line "
            "reason citing the ceo skill; the owner accepts or changes them as chips.")


def _header_end(lines: list[str]) -> int:
    """Index of the first second-level (or deeper) heading: a goals line is only looked for above it, never in the body sections."""
    return next((i for i, l in enumerate(lines) if l.startswith("##")), len(lines))


def parse_goals(text: str) -> tuple[list[str], str | None, int | None]:
    """(tags, by, line index) of the goals line in request.md text; ([], None, None) when there is none."""
    lines = text.splitlines(keepends=True)
    for i in range(_header_end(lines)):
        m = GOALS_LINE.match(lines[i].rstrip("\r\n"))
        if not m:
            continue
        value = m.group(1)
        by = "owner"
        if value.lower().endswith(PROPOSED):
            by = "proposed"
            value = value[: -len(PROPOSED)]
        tags = [t.strip() for t in value.split(",") if t.strip()]
        if not all(TAG_RE.match(t) for t in tags):
            return [], None, i          # invalid line: no tags, by None, but its index so a write replaces it
        return tags, by, i
    return [], None, None


def format_goals_line(tags: list[str], by: str) -> str:
    """'goals: G-2, G-4' or 'goals: G-2, G-4 (proposed)' (no line ending)."""
    parts = [", ".join(tags)] if tags else []
    if by == "proposed":
        parts.append(PROPOSED)
    return "goals:" + (" " + " ".join(parts) if parts else "")


def _read_raw(slug: str, root: Path | None) -> str:
    """request.md exactly as on disk (newline='' keeps CRLF, which Path.read_text would fold)."""
    path = store.feature_dir(slug, root) / "request.md"
    if not path.is_file():
        raise store.StoreError("no such file: request.md")
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def get_goals(slug: str, root: Path | None = None) -> dict:
    """{'tags': [...], 'by': 'owner'|'proposed'|None}; an empty list and None when there is no goals line."""
    store.feature_dir(slug, root)            # unknown slug -> StoreError('no such feature') -> 404
    path = store.feature_dir(slug, root) / "request.md"
    if not path.is_file():
        return {"tags": [], "by": None}
    tags, by, at = parse_goals(_read_raw(slug, root))
    if at is not None and by is None and (slug, at) not in _logged:
        _logged.add((slug, at))
        log.warning("finding: %s request.md has an invalid goals: line (line %d); treated as no tags", slug, at + 1)
    return {"tags": tags, "by": by}


def _clean_tags(tags) -> list[str]:
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ValueError("tags must be a list of goal ids such as ['G-2']")
    out: list[str] = []
    for t in tags:
        t = t.strip().upper()
        if t and t not in out:
            out.append(t)
    return out


def _with_line(text: str, new_line: str, at: int | None) -> str:
    """Replace line `at` with new_line (keeping its line ending), or insert new_line under the first '# ' title (else at the top)."""
    lines = text.splitlines(keepends=True)
    first = next((l for l in lines if l.endswith(("\n", "\r"))), "")
    eol = "\r\n" if first.endswith("\r\n") else "\r" if first.endswith("\r") else "\n"
    if at is not None:
        old = lines[at]
        ending = old[len(old.rstrip("\r\n")):]
        lines[at] = new_line + ending
        return "".join(lines)
    title = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    if title is None:
        return new_line + eol + text
    if not lines[title].endswith(("\n", "\r")):
        lines[title] += eol
    lines.insert(title + 1, new_line + eol)
    return "".join(lines)


def set_goals(slug: str, tags, by, root: Path | None = None) -> dict:
    """Write the goals line. Checks, in order, and nothing is written when one fails:
    unknown slug (StoreError -> 404), bad tags/by (ValueError -> 400), unreadable or empty goals page (GoalPageError -> 400),
    an id not on the page (UnknownGoalError -> 400), a proposed write over owner tags (OwnerSetError -> 409)."""
    store.feature_dir(slug, root)
    if by not in BY_VALUES:
        raise ValueError("by must be 'owner' or 'proposed'")
    clean = _clean_tags(tags)
    allowed = allowed_goal_ids(skill_page_path())
    unknown = [t for t in clean if t not in allowed]
    if unknown:
        raise UnknownGoalError(f"unknown goal id(s): {', '.join(unknown)}; the goals page lists {', '.join(allowed)}")
    raw = _read_raw(slug, root)
    _, current_by, at = parse_goals(raw)
    if current_by == "owner" and by == "proposed":
        raise OwnerSetError("the owner set the goal tags of this feature; a proposed update does not replace them")
    new_text = _with_line(raw, format_goals_line(clean, by), at)
    if new_text != raw:
        store.write_file(slug, "request.md", new_text, root)
    return {"tags": clean, "by": by}
