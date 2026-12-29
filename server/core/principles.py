"""The owner's principles for the Grill: one compact line per P-n, and the file the full paragraphs live in.

The shared index is ~/.local/state/principles/index.md (one `P-n: ...` line per principle, built by the pipeline-ops
principles index). When that file is not there yet, the same one-line-per-P-n text is built here from
~/.claude/skills/principles/SKILL.md, behind this one loader, so it switches to the shared file with no other change.
Read-only: nothing here writes either file. Standard library only; no timers, the files are read when a seed is built.
"""
from __future__ import annotations

import re
from pathlib import Path

INDEX_LINE = re.compile(r"^\s*(P-\d+):\s*(.+?)\s*$")
SKILL_HEADING = re.compile(r"^\*\*(P-\d+) (.+?)\*\*\s*(.*)$")
PLAN_QUESTION = re.compile(r"^- Plan question:\s*(.+?)\s*$")
NEW_HEADING = re.compile(r"^##\s+(P-\d+)\s+(.+?)\s*$")


def index_path() -> Path:
    return Path.home() / ".local" / "state" / "principles" / "index.md"


def skill_path() -> Path:
    return Path.home() / ".claude" / "skills" / "principles" / "SKILL.md"


def parse_index(text: str) -> list[dict]:
    """[{'id': 'P-3', 'text': ...}] in file order; a repeated id keeps its first line."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        m = INDEX_LINE.match(line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            out.append({"id": m.group(1), "text": m.group(2)})
    return out


def index_from_skill(text: str) -> str:
    """One `P-n: <title> <rule>  Plan question: <q>` line per principle in the skill text; '' when it has none."""
    found, current = [], None
    for raw in (text or "").splitlines():
        line = raw.strip()
        h = SKILL_HEADING.match(line)
        if h:
            current = {"id": h.group(1), "title": h.group(2).strip(), "rule": h.group(3).strip(), "question": ""}
            found.append(current)
            continue
        n = NEW_HEADING.match(line)
        if n:
            current = {"id": n.group(1), "title": n.group(2).strip(), "rule": "", "question": "", "want_rule": True}
            found.append(current)
            continue
        if current is None:
            continue
        if current.get("want_rule") and line:
            current["want_rule"] = False
            if not PLAN_QUESTION.match(line):
                current["rule"] = line
                continue
        if not current["question"]:
            q = PLAN_QUESTION.match(line)
            if q:
                current["question"] = q.group(1)
    return "\n".join(
        f"{p['id']}: {p['title']} {p['rule']}" + (f"  Plan question: {p['question']}" if p["question"] else "") for p in found)


def _read(path: Path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def load_principles(index: Path | None = None, skill: Path | None = None) -> dict:
    """Load the principles for one seed. Never raises.

    Returns {'principles': [{'id','text'}], 'text': 'P-1: ...\\nP-2: ...', 'source': 'index'|'skill'|'none',
    'file': <the file holding the full paragraphs, '' when it is not on disk>, 'error': '' or what is missing}.
    The index wins; else an index built from the skill file; else nothing and an error that names both paths.
    """
    index = Path(index) if index is not None else index_path()
    skill = Path(skill) if skill is not None else skill_path()
    file_ = str(skill) if skill.is_file() else ""
    items = parse_index(_read(index) or "")
    source = "index"
    if not items:
        items = parse_index(index_from_skill(_read(skill) or ""))
        source = "skill"
    if not items:
        return {"principles": [], "text": "", "source": "none", "file": file_,
                "error": f"no principles index at {index} and no P-n rules in {skill}"}
    return {"principles": items, "text": "\n".join(f"{p['id']}: {p['text']}" for p in items),
            "source": source, "file": file_, "error": ""}
