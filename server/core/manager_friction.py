"""Friction tasks written by the feature manager: the template, the validator, the model draft and its record. Standard library only.

A friction task is a defect of the SYSTEM that stopped a feature's piece. It has four sections, each a line that starts with the name and a colon:

  SAW:         what was observed, with evidence (ids, times, exact messages). Gathered by code, never by the model.
  COST:        what it cost.
  WANTED:      the change.
  ACCEPTANCE:  the checks, naming at least one test (a test file or a test command).

render_template(facts) builds the skeleton from gathered facts. draft(facts, model_call) asks a model to fill ONLY the prose of COST, WANTED and ACCEPTANCE:
the heading and the SAW section of the result are always the template's own, whatever the model returned. The model is an injected callable (prompt -> text);
in the pipeline it is Haiku through the manager's provider, in tests a fake. validate(text) is the gate between a draft and a filed task.
record_draft writes the outcome to the feature's manager.jsonl (server/core/manager_ledger.py), so a dry run measures how often a draft passes with no human
edit. No go-live threshold is coded here: the owner picks it from the measured rate.

find_open_friction says whether the same thing was already reported, by the signature of its SAW text. This module files nothing and calls no route.
It is called only when the manager's decide() returns FILE-FIX on an event wake-up: no timer, no sleep loop, no poll.
"""
import hashlib
import json
import re
from pathlib import Path

from . import filing, manager_ledger, status

SECTIONS = ("SAW", "COST", "WANTED", "ACCEPTANCE")
MODEL_SECTIONS = ("COST", "WANTED", "ACCEPTANCE")
OPEN_STATES = ("adhoc", "pending", "drafting", "review", "approved", "blocked", "needs-clarification", "awaiting-confirm")
DRAFT_OUTCOME = "FRICTION-DRAFT"
# A section line: the name, optionally a note in brackets (the tasks sessions write say "SAW (2026-11-30, operator session):"), then a colon.
_HEAD = re.compile(r"^(SAW|COST|WANTED|ACCEPTANCE)(?:[ \t]*\([^)\n]*\))?:[ \t]*", re.M)
_PLACEHOLDER = re.compile(r"^\s*<[^>\n]*>\s*$")
# A named test: a test file, or a command that runs tests.
_TEST = re.compile(r"(\btests?/[\w./-]+|\btest_[\w-]+\.py\b|\b[\w./-]+_test\.py\b|\b[\w./-]+\.test\.[cm]?[jt]sx?\b|\bpython3? -m (?:unittest|pytest)\b|\bpytest\b|\bnode (?:--[\w=./-]+ )*--test\b|\bnpm (?:run )?test\b)")


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def render_template(facts: dict) -> str:
    """The skeleton of a friction task. facts: slug, key (the piece), repo (where the fix belongs), saw (a string or a list of evidence lines); optional
    cost, wanted, acceptance. A section with no fact gets a placeholder in angle brackets, which validate() rejects until it is filled."""
    f = facts if isinstance(facts, dict) else {}
    saw = f.get("saw")
    saw = "\n".join(_text(x) for x in saw if _text(x)) if isinstance(saw, (list, tuple)) else _text(saw)
    head = f"FRICTION while managing feature '{_text(f.get('slug')) or '?'}', piece {_text(f.get('key')) or '?'}\nRepo: {_text(f.get('repo')) or '?'}"
    body = [
        f"SAW: {saw or '<what was observed: ids, times, exact messages>'}",
        f"COST: {_text(f.get('cost')) or '<what it cost: which piece waited, how long>'}",
        f"WANTED: {_text(f.get('wanted')) or '<the change, one numbered point per behaviour>'}",
        f"ACCEPTANCE: {_text(f.get('acceptance')) or '<the checks; name at least one test file or test command>'}",
    ]
    return head + "\n\n" + "\n\n".join(body) + "\n"


def sections(text: str) -> dict:
    """{section name: its text} for the sections present; the text of a section runs to the next section line."""
    s = text if isinstance(text, str) else ""
    marks = list(_HEAD.finditer(s))
    return {m.group(1): s[m.end():(marks[i + 1].start() if i + 1 < len(marks) else len(s))].strip() for i, m in enumerate(marks)}


def validate(text: str) -> dict:
    """{ok, missing}. missing lists each section that is absent, empty or still a placeholder, and 'ACCEPTANCE (no test named)' when the
    acceptance names neither a test file nor a test command."""
    got = sections(text)
    missing = [name for name in SECTIONS if not got.get(name) or _PLACEHOLDER.match(got[name])]
    if "ACCEPTANCE" not in missing and not _TEST.search(got["ACCEPTANCE"]):
        missing.append("ACCEPTANCE (no test named)")
    return {"ok": not missing, "missing": missing}


def signature(saw: str) -> str:
    """A stable short name for 'the same observation': ids, numbers, hashes and spacing do not count."""
    t = _text(saw).lower()
    t = re.sub(r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+)*-\d{6,}\b", "<id>", t)      # a task id (words joined by hyphens, ending in its number): which task does not matter
    t = re.sub(r"\bhub\d+(?:-\d+)?\b", "<hub>", t)
    t = re.sub(r"\b[0-9a-f]{7,40}\b", "<hex>", t)
    t = re.sub(r"\d+(?:\.\d+)?", "N", t)
    t = re.sub(r"\s+", " ", t)[:400]
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:16]


def _prompt(template: str) -> str:
    return ("Fill in the friction task below. Write ONLY the text of the COST, WANTED and ACCEPTANCE sections, each starting with its name and a colon on "
            "its own line. Do not change or repeat the heading or the SAW section. Use only what SAW says: invent no file, id or number. ACCEPTANCE must "
            "name at least one test file or test command.\n\n" + template)


def draft(facts: dict, model_call) -> dict:
    """Ask the model for the prose and validate the result. Never raises for a model problem.
    -> {ok, missing, text, signature, modelFailed, error}. The heading and SAW of `text` are the template's own."""
    template = render_template(facts)
    base = sections(template)
    sig = signature(base.get("SAW", ""))
    try:
        answer = model_call(_prompt(template))
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("the model returned no text")
    except Exception as e:  # noqa: BLE001 - any failure of the injected call is a failed draft, never a crash of the manager
        v = validate(template)
        return {"ok": False, "missing": v["missing"], "text": template, "signature": sig, "modelFailed": True, "error": str(e)[:300]}
    got = sections(answer)
    head = template.split("\n\n", 1)[0]
    parts = [f"SAW: {base.get('SAW', '')}"] + [f"{name}: {got.get(name) or base.get(name, '')}" for name in MODEL_SECTIONS]
    text = head + "\n\n" + "\n\n".join(parts) + "\n"
    v = validate(text)
    return {"ok": v["ok"], "missing": v["missing"], "text": text, "signature": sig, "modelFailed": False, "error": None}


def record_draft(slug: str, result: dict, root: Path | None = None, edited: bool = False) -> dict:
    """Append the draft's outcome to the feature's manager.jsonl as a decision row; returns the row. `edited` says a person changed the text before filing."""
    r = result if isinstance(result, dict) else {}
    evidence = {"passed": r.get("ok") is True, "missing": list(r.get("missing") or []), "edited": bool(edited), "signature": r.get("signature"),
                "modelFailed": r.get("modelFailed") is True}
    if r.get("error"):
        evidence["error"] = str(r["error"])[:300]
    return manager_ledger.append(slug, {"kind": "decision", "outcome": DRAFT_OUTCOME, "evidence": evidence}, root)


def _open_in_queue(pipeline_dir: str, sig: str):
    """(task id, state) of an open task in that pipeline whose own SAW section has this signature, else None."""
    q = Path(pipeline_dir) / "queue"
    for state in OPEN_STATES:
        d = q / state
        files = sorted(d.rglob("*.json")) if d.is_dir() else []
        for p in files:
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            raw = ((rec.get("promptContext") or {}).get("rawText") or "") if isinstance(rec, dict) else ""
            saw = sections(raw).get("SAW")
            if saw and signature(saw) == sig:
                return (rec.get("id") or p.stem, state)
    return None


def find_open_friction(facts: dict, root: Path | None = None) -> dict:
    """Was this already reported? -> {found, where, id, state, signature}.
    1. The feature's own friction list: a friction row that carries this signature and is not fixed (state open or in-flight). When its id is a task in
       the target repo's queue (status.find_task), the task's present queue state is reported too.
    2. The target repo's queues (filing.project_for(facts['repo'])): an open task whose SAW section has the same signature."""
    f = facts if isinstance(facts, dict) else {}
    saw = f.get("saw")
    saw = "\n".join(_text(x) for x in saw if _text(x)) if isinstance(saw, (list, tuple)) else _text(saw)
    sig = signature(saw)
    none = {"found": False, "where": None, "id": None, "state": None, "signature": sig}
    project = None
    try:
        project = filing.project_for(_text(f.get("repo")))
    except Exception:  # noqa: BLE001 - an unknown repo has no queue to look in; the feature's own list still counts
        project = None
    slug = _text(f.get("slug"))
    if slug:
        latest = {}
        try:
            for r in manager_ledger.rows(slug, root):
                if r.get("kind") == "friction":
                    latest[r["id"]] = {**latest.get(r["id"], {}), **{k: v for k, v in r.items() if v is not None}}
        except Exception:  # noqa: BLE001 - no such feature folder: nothing recorded
            latest = {}
        for fid, r in latest.items():
            if r.get("signature") == sig and r.get("state") in ("open", "in-flight"):
                state = None
                if project:
                    state = status.find_task(project["pipelineDir"], fid)[0]
                return {"found": True, "where": "ledger", "id": fid, "state": state or r.get("state"), "signature": sig}
    if project:
        hit = _open_in_queue(project["pipelineDir"], sig)
        if hit:
            return {"found": True, "where": "queue", "id": hit[0], "state": hit[1], "signature": sig}
    return none
