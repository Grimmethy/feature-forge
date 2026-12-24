"""Helpers for the grill seed prompt: a repo docs section and a depth-limited file tree.

Pure reads over one repo root. Standard library only, so it runs under a bare python3.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

DOCS = ("CONTEXT.md", "CLAUDE.md", "AGENTS.md", "README.md")
SKIP_ANYWHERE = frozenset({"node_modules", "__pycache__"})
SKIP_ROOT_CHILDREN = frozenset({"queue", "task-logs", "graphify-out"})
TREE_MAX_DEPTH = 3              # path parts, directories counted
TREE_MAX_LINES = 300
TREE_MAX_CHARS = 8000
NO_HEADING = "(no heading)"
LESSONS_PATH = Path('.grill/reviewer-lessons.json')
LESSONS_TOP = 5
log = logging.getLogger(__name__)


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


def _valid_lesson(item) -> bool:
    if not isinstance(item, dict):
        return False
    if 'class' not in item or 'example' not in item or 'count' not in item:
        return False
    if not isinstance(item['class'], str) or not item['class'].strip():
        return False
    if not isinstance(item['example'], str) or not item['example'].strip():
        return False
    count = item['count']
    return isinstance(count, (int, float)) and not isinstance(count, bool)


def _read_lessons(path):
    """Return (validated entries, skipped count), or None when the file is missing, unreadable or not a JSON list."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    valid, skipped = [], 0
    for item in data:
        if _valid_lesson(item):
            valid.append({'class': item['class'], 'example': item['example'], 'count': item['count']})
        else:
            skipped += 1
            log.warning('lessons: dropped invalid item %r', item)
    return valid, skipped


def load_reviewer_lessons(path=LESSONS_PATH) -> tuple[list[dict], int]:
    """Return (top LESSONS_TOP validated lessons sorted by (-count, class), skipped count). Never raises."""
    read = _read_lessons(path)
    if read is None:
        log.info('lessons: 0 used, 0 skipped (file missing or invalid: %s)', path)
        return [], 0
    valid, skipped = read
    valid.sort(key=lambda e: (-e['count'], e['class']))
    top = valid[:LESSONS_TOP]
    log.info('lessons: %d used, %d skipped', len(top), skipped)
    return top, skipped


def reviewer_lessons_block(path=LESSONS_PATH) -> str:
    """Render the top lessons as a prompt block, or '' when there are none or the file is absent or invalid."""
    top, _ = load_reviewer_lessons(path)
    if not top:
        return ''
    lines = ['Recurring reviewer objections to avoid:']
    lines += ['- ' + e['class'] + ': ' + e['example'] for e in top]
    return '\n'.join(lines) + '\n'


def _verdict_reasons(verdict) -> list:
    """Return (class, reason) pairs from verdict['reasons'], where each item has 'class' and 'reason' keys."""
    reasons = verdict.get('reasons') if isinstance(verdict, dict) else getattr(verdict, 'reasons', None)
    pairs = []
    for r in reasons or []:
        if not isinstance(r, dict):
            continue
        cls, reason = r.get('class'), r.get('reason')
        if isinstance(cls, str) and cls.strip() and isinstance(reason, str) and reason.strip():
            pairs.append((cls.strip(), reason.strip()))
    return pairs


def write_reviewer_lessons(verdict, path=LESSONS_PATH) -> None:
    """Count each reviewer reason class, store its latest reason as the example, write atomically. Never raises."""
    try:
        pairs = _verdict_reasons(verdict)
        if not pairs:
            return
        read = _read_lessons(path)
        if read is None:
            if Path(path).exists():
                log.warning('lessons: %s is invalid; rewriting it from this verdict', path)
            entries = {}
        else:
            entries = {e['class']: e for e in read[0]}
        for cls, reason in pairs:
            entry = entries.get(cls)
            if entry is None:
                entries[cls] = {'class': cls, 'example': reason, 'count': 1}
            else:
                entry['count'] += 1
                entry['example'] = reason
        out = sorted(entries.values(), key=lambda e: (-e['count'], e['class']))
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix='.reviewer-lessons-', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(out, fh, indent=2)
                fh.write('\n')
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception as exc:
        log.warning('lessons: could not write %s: %s', path, exc)
