"""Reuse before building (principle P-14) for the Grill: which existing entry already covers a request.

Uses the existing similar-features search (store.get_similar_features, the one behind GET /api/features/similar; it takes its
words from search_utils.extract_words, as the search route's word mode does) and, when the target repo is known, that repo's
open pipeline tasks (filing.list_open_tasks). No new search code. Pure reads; standard library only; no timers.

'Covers most of the request' means the entry shares more than half of the request's distinct words.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import filing, search_utils, store

REPO_LINE = re.compile(r"^repo:\s*\S+\s*$", re.M | re.I)


def request_words(title: str, text: str) -> set[str]:
    return {w.lower() for w in search_utils.extract_words(f"{title}\n{REPO_LINE.sub('', text or '')}")}


def covers_most(shared: int, total: int) -> bool:
    return total > 0 and shared * 2 > total


def closest_entries(title: str, text: str, root: Path | None = None, exclude_slug: str | None = None) -> list[dict]:
    """Existing entries sharing words with the request, closest first: the similar-features hit plus 'coverage' (shared / request words)."""
    total = len(request_words(title, text))
    out = []
    for hit in store.get_similar_features(title, REPO_LINE.sub("", text or ""), root):
        if hit["slug"] == exclude_slug:
            continue
        out.append(dict(hit, coverage=round(hit["overlap"] / total, 2) if total else 0.0,
                        covers_most=covers_most(hit["overlap"], total)))
    return out


def matching_tasks(title: str, text: str, tasks: list[dict]) -> list[dict]:
    """Open tasks whose title is mostly made of the request's words."""
    wanted = request_words(title, text)
    out = []
    for t in tasks:
        words = {w.lower() for w in search_utils.extract_words(t.get("title", ""))}
        if covers_most(len(words & wanted), len(words)):
            out.append(t)
    return out


def recommend(title: str, text: str, root: Path | None = None, repo: str = "", exclude_slug: str | None = None,
              tasks: list[dict] | None = None) -> dict:
    """{'action': 'add-to-entry' | 'new', 'entry': closest hit or None, 'tasks': [...], 'text': the recommendation in words}.

    'add-to-entry' when the closest entry covers most of the request; its text names that entry. Open tasks come from `tasks`
    when given, else from the repo's pipeline queue ([] without a repo)."""
    entries = closest_entries(title, text, root, exclude_slug)
    best = entries[0] if entries else None
    if tasks is None:
        tasks = filing.list_open_tasks(repo) if repo else []
    near = matching_tasks(title, text, tasks)
    lines = []
    if best and best["covers_most"]:
        action = "add-to-entry"
        lines.append(f"RECOMMENDED ANSWER to \"new entry or add to an existing one?\": add as items to entry `{best['slug']}` "
                     f"(\"{best['title']}\", {best['state']}), which covers {int(best['coverage'] * 100)}% of this request's words (P-14).")
    else:
        action = "new"
        closest = (f"The closest entry is `{best['slug']}` (\"{best['title']}\", {int(best['coverage'] * 100)}% of the request's words); "
                   if best else "No existing entry shares words with this request. ")
        lines.append(closest + "No entry covers most of it, so a new entry is fine: say what was closest and why this differs (P-14).")
    for t in near:
        lines.append(f"Open task `{t['id']}` ({t['state']}): {t['title']}. Extend it instead of filing a duplicate (P-14).")
    return {"action": action, "entry": best, "tasks": near, "text": "\n".join(lines)}
