"""The Proposals page's main list (design D12, owner 2026-12-04): every result labelled use or adapt in every features/*/prior-art.md,
with its feature, its Grill adopt question, whether the feature waits on the owner's answer (features/<slug>/adopt-pending) and the
recorded answer (features/<slug>/adopt-cases.jsonl). Reads through server/core/prior_art.py; files that do not parse are skipped.

adopt_rows(root) -> [{"slug", "title", "name", "url", "label", "license", "stars", "last_commit", "reason", "key", "question",
                      "waiting": bool, "answer": case | None, "searched"}]
Order: unanswered rows first, then by feature slug, then by the row's place in the file.
"""
from pathlib import Path

from . import adopt_cases, adopt_pending, prior_art, store


def _title(fdir: Path) -> str:
    req = fdir / "request.md"
    if req.is_file():
        for line in req.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                return line[2:].strip()
    return fdir.name


def adopt_rows(root: Path | None = None) -> list[dict]:
    base = Path(root) if root is not None else store.DEFAULT_ROOT
    if not base.is_dir():
        return []
    rows = []
    for fdir in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")):
        loaded = prior_art.load_prior_art(fdir / "prior-art.md")
        if loaded["state"] not in ("done", "nothing-found"):
            continue
        results = adopt_cases.adopt_results(loaded["parsed"])
        if not results:
            continue
        answered = adopt_cases.answered_keys(fdir)
        waiting = adopt_pending.is_pending(fdir)
        title = _title(fdir)
        for i, r in enumerate(results):
            key = r.get("url") or r.get("name")
            rows.append({
                "slug": fdir.name, "title": title, "order": i,
                "name": r.get("name"), "url": r.get("url"), "label": r["label"], "license": r.get("license"),
                "stars": r.get("stars"), "last_commit": r.get("last_commit"), "reason": r.get("reason"),
                "key": key, "question": adopt_pending.adopt_question(r),
                "waiting": waiting, "answer": answered.get(key),
                "searched": loaded["parsed"]["searched"].isoformat(),
            })
    rows.sort(key=lambda x: (x["answer"] is not None, x["slug"], x["order"]))
    for x in rows:
        del x["order"]
    return rows
