"""Pure string checks for a filed item's text: dangling repo paths, item ids and the kind marker. No model call, no filing side effects."""
from __future__ import annotations

import os
import re

# A repo-relative path: at least one slash, ending in a file extension. Not preceded by a slash, dot, colon, dash or word character, so parts of absolute paths and of URLs are not picked up.
PATH_RE = re.compile(r"(?<![\w/.:\-])([\w.\-]+(?:/[\w.\-]+)+\.[A-Za-z0-9]+)(?![\w/])")
ITEM_RE = re.compile(r"(?<![\w-])FF-\d+(?!\w)")
KIND_RE = re.compile(r"\bkind:\s*(build|decision|measurement)\b", re.I)


def _unique(values) -> list[str]:
    seen: list[str] = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return seen


def find_path_refs(text: str, repo_root: str) -> list[str]:
    """Repo-relative paths named in text that do not exist under repo_root, de-duplicated in order of first appearance. Absolute paths and URLs are skipped."""
    found = []
    for m in PATH_RE.finditer(text or ""):
        token = m.group(1)
        if "://" in (text or "")[max(0, m.start() - 8):m.end()]:
            continue
        if not os.path.exists(os.path.join(repo_root, token)):
            found.append(token)
    return _unique(found)


def find_item_refs(text: str) -> list[str]:
    """Item ids (FF-<n>) named in text, de-duplicated in order of first appearance."""
    return _unique(m.group(0) for m in ITEM_RE.finditer(text or ""))


def classify_kind(text: str) -> str:
    """The kind named by the first explicit 'kind: build|decision|measurement' marker in text; 'build' when there is none."""
    m = KIND_RE.search(text or "")
    return m.group(1).lower() if m else "build"
