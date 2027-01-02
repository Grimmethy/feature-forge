"""Data for the Prior art panel on a feature's page.

panel(feature_dir) -> {
  "state": no-search | error | failed | nothing-found | done,
  "message": one line for the top of the panel,
  "searched": ISO date | None, "error": str | None,
  "failures": ['<step> (failed: ...)' lines from the search],
  "counts": {use, adapt, learn, ignore}, "total": n,
  "adopt": [use/adapt rows, each with "answer" (the recorded case) or None],
  "others": [the first OTHERS_LIMIT learn/ignore rows], "othersTotal": n,
  "pending": bool  (features/<slug>/adopt-pending exists),
  "queries": n
}
Searches can hold thousands of learn rows (npm), so only the first OTHERS_LIMIT are sent; use/adapt rows are always all sent.
"""
import json
from pathlib import Path

from . import adopt_cases, adopt_pending, license_overrides, prior_art

OTHERS_LIMIT = 200


def _message(state: str, parsed: dict | None, open_count: int, error: str | None) -> str:
    if state == "no-search":
        return "No prior-art search yet."
    if state == "error":
        return f"prior-art.md could not be read: {error}"
    if state == "failed":
        return "The search failed: retry the search before building."
    if state == "nothing-found":
        return "Search finished: nothing found."
    n = len(adopt_cases.adopt_results(parsed))
    if not n:
        return "Search finished: no result to adopt."
    if open_count:
        return f"{open_count} of {n} use/adapt result(s) wait for an adopt-or-build answer."
    return f"All {n} use/adapt result(s) answered."


def _held_reasons(feature_dir) -> dict:
    """{key: reason} from adopt-held.jsonl; a later row for a key wins. Missing file or bad lines give nothing."""
    p = Path(feature_dir) / adopt_cases.HELD
    if not p.is_file():
        return {}
    out = {}
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return {}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("key"):
            out[row["key"]] = str(row.get("reason") or "").strip()
    return out


def _decision_line(case: dict | None, held: dict, key) -> str | None:
    """'adopt — reason' / 'build — reason' from the case, 'for CEO: reason' for a held key with no case, else None."""
    if case:
        ans = case.get("answer")
        if ans not in adopt_cases.ANSWERS:
            return None
        reason = str(case.get("decisionReason") or "").strip()
        return f"{ans} — {reason}" if reason else ans
    if key in held:
        reason = held[key]
        return f"for CEO: {reason}" if reason else "for CEO"
    return None


def panel(feature_dir) -> dict:
    fdir = Path(feature_dir)
    loaded = prior_art.load_prior_art(fdir / "prior-art.md")
    parsed = loaded["parsed"]
    # Apply recorded license overrides in place so adopt_results and counts see them.
    overrides = license_overrides.read_overrides(fdir)
    if parsed:
        for r in parsed["results"]:
            ov = overrides.get(r.get("url"))
            if ov:
                r["label"] = ov["label"]
                r["override_note"] = "license override by owner"
    results = parsed["results"] if parsed else []
    answered = adopt_cases.answered_keys(fdir)
    held = _held_reasons(fdir)
    adopt = []
    for r in adopt_cases.adopt_results(parsed):
        row = {k: v for k, v in r.items() if k != "lineno"}
        row["key"] = r.get("url") or r.get("name")
        row["answer"] = answered.get(row["key"])
        row["decisionLine"] = _decision_line(row["answer"], held, row["key"])
        # Carry starredAt / starError from the recorded case onto the panel row (FF-5 courtesy star).
        if row["answer"]:
            row["starredAt"] = row["answer"].get("starredAt")
            row["starError"] = row["answer"].get("starError")
        adopt.append(row)
    others_all = [r for r in results if r.get("label") not in ("use", "adapt")]
    others = [{k: v for k, v in r.items() if k != "lineno"} for r in others_all[:OTHERS_LIMIT]]
    counts = {label: 0 for label in ("use", "adapt", "learn", "ignore")}
    for r in results:
        counts[r["label"]] = counts.get(r["label"], 0) + 1
    open_count = sum(1 for a in adopt if a["answer"] is None)
    return {
        "state": loaded["state"],
        "message": _message(loaded["state"], parsed, open_count, loaded["error"]),
        "searched": parsed["searched"].isoformat() if parsed else None,
        "error": loaded["error"],
        "failures": [f["text"] for f in parsed.get("failures", [])] if parsed else [],
        "counts": counts, "total": len(results),
        "adopt": adopt, "others": others, "othersTotal": len(others_all),
        "pending": adopt_pending.is_pending(fdir),
        "queries": len(parsed["queries"]) if parsed else 0,
    }
