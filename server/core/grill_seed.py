"""Helpers for the grill seed prompt: a repo docs section and a depth-limited file tree.

Pure reads over one repo root. Standard library only, so it runs under a bare python3.
"""
from __future__ import annotations

import os
from pathlib import Path

DOCS = ("CONTEXT.md", "CLAUDE.md", "AGENTS.md", "README.md")
SKIP_ANYWHERE = frozenset({"node_modules", "__pycache__"})
SKIP_ROOT_CHILDREN = frozenset({"queue", "task-logs", "graphify-out"})
TREE_MAX_DEPTH = 3              # path parts, directories counted
TREE_MAX_LINES = 300
TREE_MAX_CHARS = 8000
NO_HEADING = "(no heading)"


def docs_section(repo_root) -> tuple[list[str], dict]:
    """List each repo doc present at the root: size and first heading, plus a read instruction.

    Body text is never included.
    """
    root = Path(repo_root)
    lines: list[str] = []
    stats = {"docs_checked_missing": 0, "docs_listed": 0}
    for name in DOCS:
        path = root / name
        if not path.is_file():
            stats["docs_checked_missing"] += 1
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        heading = NO_HEADING
        for raw in text.splitlines():
            stripped = raw.strip()
            if stripped.startswith("#"):
                title = stripped.lstrip("#").strip()
                if title:
                    heading = title
                break
        lines.append(f"{name} ({len(text)} chars) \u2014 {heading}")
        lines.append(f"Read {name} when you need its rules")
        stats["docs_listed"] += 1
    return lines, stats


def _skip_by_rule(rel_parts: tuple) -> bool:
    if any(part.startswith(".") or part in SKIP_ANYWHERE for part in rel_parts):
        return True
    return rel_parts[0] in SKIP_ROOT_CHILDREN


def tree_lines(repo_root) -> tuple[list[str], dict]:
    """List files and directories up to TREE_MAX_DEPTH path parts, capped by lines and characters."""
    root = Path(repo_root)
    entries: list[str] = []
    skipped = 0
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        here = () if rel == os.curdir else Path(rel).parts
        kept_dirs = []
        for d in sorted(dirnames):
            parts = here + (d,)
            if _skip_by_rule(parts):
                skipped += 1
                continue
            if len(parts) > TREE_MAX_DEPTH:
                continue
            kept_dirs.append(d)
            entries.append("/".join(parts) + "/")
        dirnames[:] = kept_dirs  # prune: never descend past the depth limit or into skipped dirs
        for f in sorted(filenames):
            parts = here + (f,)
            if _skip_by_rule(parts):
                skipped += 1
                continue
            entries.append("/".join(parts))
    entries.sort()

    total = len(entries)
    full_chars = sum(len(e) + 1 for e in entries)
    if total <= TREE_MAX_LINES and full_chars <= TREE_MAX_CHARS:
        out, omitted = entries, 0
    else:
        marker_reserve = len(f"... {total} more entries omitted") + 1
        line_budget = TREE_MAX_LINES - 1
        char_budget = TREE_MAX_CHARS - marker_reserve
        out, chars = [], 0
        for e in entries:
            if len(out) + 1 > line_budget or chars + len(e) + 1 > char_budget:
                break
            out.append(e)
            chars += len(e) + 1
        omitted = total - len(out)
        out.append(f"... {omitted} more entries omitted")

    stats = {
        "tree_skipped_by_rule": skipped,
        "tree_omitted_by_cap": omitted,
        "tree_truncated": omitted > 0,
    }
    return out, stats
