"""Every adopt-or-build answer is recorded as a labelled case (design D17: a later system learns when to adopt from these).

features/<slug>/adopt-cases.jsonl, one JSON object per line:
  {"slug", "searched", "name", "url", "label", "license", "stars", "last_commit", "reason",   <- the search result, from prior-art.md
   "answer": "adopt" | "build", "ownerReason", "answeredAt"}
The result's fields (label included) always come from the parsed prior-art.md, never from the caller.
Idempotent per result: the key is slug + url (contract rows have a url; an old-format row without one uses its name), so a repeat
answer for the same result returns the recorded case and appends nothing.
Order: the case is appended first, then adopt-pending is removed once every use/adapt result has a case; a crash between the two
leaves the marker, and the idempotent key stops a duplicate case on the retry.
"""
import datetime
import json
from pathlib import Path

from . import adopt_pending, prior_art

ANSWERS = ("adopt", "build")
CASES = "adopt-cases.jsonl"
HELD = "adopt-held.jsonl"


class AdoptAnswerError(ValueError):
    pass


def _key(result: dict) -> str:
    return result.get("url") or result.get("name") or ""


def read_cases(feature_dir) -> list[dict]:
    p = Path(feature_dir) / CASES
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def answered_keys(feature_dir) -> dict:
    """{result key: case} for every recorded answer of this feature."""
    return {c.get("url") or c.get("name"): c for c in read_cases(feature_dir)}


def _held_keys(feature_dir) -> set:
    """Keys the system held (no adopt-or-build question for them): the `key` of each adopt-held.jsonl row."""
    p = Path(feature_dir) / HELD
    if not p.is_file():
        return set()
    out = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("key"):
            out.add(row["key"])
    return out


def adopt_results(parsed: dict | None) -> list[dict]:
    """The results that need an adopt-or-build answer: labelled use or adapt."""
    if not parsed:
        return []
    return [r for r in parsed.get("results", []) if r.get("label") in ("use", "adapt")]


def open_questions(feature_dir) -> list[str]:
    """Adopt-or-build questions still without an answer, from the feature's prior-art.md."""
    loaded = prior_art.load_prior_art(Path(feature_dir) / "prior-art.md")
    if loaded["state"] not in ("done", "nothing-found"):
        return []
    done = answered_keys(feature_dir)
    held = _held_keys(feature_dir)
    return [adopt_pending.adopt_question(r) for r in adopt_results(loaded["parsed"]) if _key(r) not in done and _key(r) not in held]


def record_answer(feature_dir, key: str, answer: str, owner_reason: str = "", answered_at: str | None = None) -> dict:
    """Record the owner's adopt-or-build answer for the use/adapt result whose url (or name) is `key`.

    Returns {"case": dict, "created": bool, "pending": bool}. Raises AdoptAnswerError for a bad answer, a missing or unreadable
    prior-art.md, or a key that is not a use/adapt result of this feature.
    """
    if answer not in ANSWERS:
        raise AdoptAnswerError(f"answer must be one of {', '.join(ANSWERS)}")
    fdir = Path(feature_dir)
    loaded = prior_art.load_prior_art(fdir / "prior-art.md")
    if loaded["state"] not in ("done", "nothing-found"):
        raise AdoptAnswerError(f"prior-art.md is {loaded['state']}: nothing to answer")
    match = next((r for r in adopt_results(loaded["parsed"]) if _key(r) == key), None)
    if match is None:
        raise AdoptAnswerError(f"no use or adapt result {key!r} in prior-art.md")
    existing = answered_keys(fdir).get(key)
    created = False
    if existing is None:
        case = {
            "slug": fdir.name,
            "searched": loaded["parsed"]["searched"].isoformat(),
            "name": match.get("name"), "url": match.get("url"), "label": match["label"],
            "license": match.get("license"), "stars": match.get("stars"), "last_commit": match.get("last_commit"),
            "reason": match.get("reason"),
            "answer": answer, "ownerReason": (owner_reason or "").strip(),
            "answeredAt": answered_at or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        }
        with open(fdir / CASES, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(case, sort_keys=True) + "\n")
        existing, created = case, True
    remaining = open_questions(fdir)
    if remaining:
        adopt_pending.mark_pending(fdir, remaining)
    else:
        adopt_pending.clear_pending(fdir)
    return {"case": existing, "created": created, "pending": bool(remaining)}


def record_decision(feature_dir, key: str, answer: str, reason: str, decided_by: str = "system") -> tuple:
    """Record a system adopt-or-build decision for the use/adapt result whose url (or name) is `key`.

    Returns (case, created). A key that is already answered returns its recorded case unchanged and writes nothing.
    Raises AdoptAnswerError for a bad answer, a prior-art.md that is not usable, or a key that is not a use/adapt result.
    """
    if answer not in ANSWERS:
        raise AdoptAnswerError(f"answer must be one of {', '.join(ANSWERS)}")
    fdir = Path(feature_dir)
    existing = answered_keys(fdir).get(key)
    if existing is not None:
        return existing, False
    loaded = prior_art.load_prior_art(fdir / "prior-art.md")
    if loaded["state"] not in ("done", "nothing-found"):
        raise AdoptAnswerError(f"prior-art.md is {loaded['state']}: nothing to decide")
    match = next((r for r in adopt_results(loaded["parsed"]) if _key(r) == key), None)
    if match is None:
        raise AdoptAnswerError(f"no use or adapt result {key!r} in prior-art.md")
    case = {
        "slug": fdir.name,
        "searched": loaded["parsed"]["searched"].isoformat(),
        "name": match.get("name"), "url": match.get("url"), "label": match["label"],
        "license": match.get("license"), "stars": match.get("stars"), "last_commit": match.get("last_commit"),
        "reason": match.get("reason"),
        "answer": answer, "ownerReason": "", "decidedBy": decided_by,
        "decisionReason": (reason or "").strip(),
        "answeredAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    with open(fdir / CASES, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(case, sort_keys=True) + "\n")
    remaining = open_questions(fdir)
    if remaining:
        adopt_pending.mark_pending(fdir, remaining)
    else:
        adopt_pending.clear_pending(fdir)
    return case, True
