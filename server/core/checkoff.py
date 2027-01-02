"""The check-off sweep: one pass over every feature that ticks the items that are done but were never logged. Standard library only.

Owner, 2026-12-01: "We need to figure out the hand check off for feature steps that were resolved but not logged. This is a clean up step so
that I can know what is done at a glance." and "The sweep should tick the clear cases itself."

A CLEAR case is ticked: the item's own task has merged (the page had not synced it), or the task was replaced and EVERY replacing task has merged.
The replacing tasks come from two places: the archived record's archive reason ('replaced by <task id>', read by status.replaced_ids), and, because a
record that cannot be archived (a coordinating hub parent) has no such reason, any MERGED task whose own text says it REPLACES this task id
(replaced_index below). The same counts in ordinary words ('This record replaces the lane task <id>'), but only in the strict form below: a task that only
mentions an id ticks nothing. Everything else is left unticked and listed with the reason: the replacement is still open, the item is lost work (archived,
and no replacing task can be found), or its task is in no pipeline.

It runs when asked (the route POST /api/features/sweep, or `python -m server.core.checkoff [--write]`); no timer. dry_run reports the same lists and
writes nothing. The ticking itself is status.sync(), so the rules cannot drift from the page's own sync.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import filing, resolve_task, status, store

# In a merged task's text: the word REPLACES (capitals, as the hand-carry template writes it) and the task ids on the rest of that line.
_REPLACES_RE = re.compile(r"\bREPLACES\b([^\n]{0,1200})")

# The same said in ordinary words. Each part is closed, read off the stored merged records (2027-01-02, 511 uses of the word before an id):
# 'replaces' opens a sentence (alone, or after 'This record', 'It' and the like), only words that name a queue record stand between it and the id,
# and the id is whole, shortened ('adhoc-ff-12-...-<number>') or its 13-digit number alone. So 'part of ...', 'the branch of ...', 'step 2 of ...', 'nothing replaces ...' are not claims.
_ID = r"`?(?:adhoc-[a-z0-9][a-z0-9-]*-\.\.\.-?\d{13}(?:-\d{1,2})?|adhoc-[a-z0-9][a-z0-9-]*-\d{13}(?:-\d{1,2})?|HUB\d{3,}-\d{2}[a-z0-9-]*|\d{13}(?:-\d{1,2})?)(?![\w-])`?"
_WORDS = (r"the|a|an|old|lane|record|task|hub|piece|pending|friction|filed|unclaimed|queue|queued|blocked|parked|open|archived|unstarted|waiting|"
          r"pipeline|adhoc|Feature|Forge|FF-\d+[a-z]?(?:/\d+[a-z])?")
_SUBJECT = r"(?:(?:This(?: record| carry| task| text)?|this (?:record|carry|task|text)|[Ii]t)(?: also)? )?"
_ID_ONE_RE = re.compile(r"(?:adhoc-[a-z0-9][a-z0-9-]*-\.\.\.-?)(\d{13}(?:-\d{1,2})?)|(adhoc-[a-z0-9][a-z0-9-]*-\d{13}(?:-\d{1,2})?|HUB\d{3,}-\d{2}[a-z0-9-]*|\d{13}(?:-\d{1,2})?)")
# A record that says it built less than the task it names: the sentence form does not count it, so the item stays open for a person.
_NARROWED_RE = re.compile(r"\bfor the slice below\b|\bnot in this (?:task|slice|piece|record)\b", re.I)
_NUMBER_RE = re.compile(r"(\d{13}(?:-\d{1,2})?)$")
_STEP_TITLE_RE = re.compile(r"\(step \d+ of \d+\)")


def _says_re(labels) -> re.Pattern:
    """The sentence form of 'replaces <id>[, <id> and <id>]'. `labels` are the registered project names, which may stand before the id."""
    words = "|".join([_WORDS] + [re.escape(x) for x in sorted(labels, key=len, reverse=True) if x])
    return re.compile(r"(?:^|[.!?;:)/])[ \t]*" + _SUBJECT + r"[Rr]eplaces (?:(?:%s) )*(%s(?:(?:, | and | \+ )%s)*)" % (words, _ID, _ID), re.M)


def _ids_by_number(projects: list[dict]) -> dict[str, set[str]]:
    """{13-digit number[-step]: task ids} from the file NAMES of every queue folder, archives included. No record is read."""
    out: dict[str, set[str]] = {}
    for project in projects:
        queue = Path(project.get("pipelineDir") or "") / "queue"
        if not project.get("pipelineDir") or not queue.is_dir():
            continue
        folders = [queue / s for s in status.QUEUE_STATES] + [queue / "done" / "_archived_no_action"]
        folders += [d for parent in (queue / "done" / "_archived", queue / "drafting") if parent.is_dir() for d in parent.iterdir() if d.is_dir()]
        for folder in folders:
            for path in folder.glob("*.json"):
                m = _NUMBER_RE.search(path.stem)
                if m:
                    out.setdefault(m.group(1), set()).add(path.stem)
    return out


def replaced_index(projects: list[dict]) -> dict[str, list[str]]:
    """{replaced task id: [merged task ids whose text says they replace it]} over the done folder of every registered project.
    Only a record with a merge time counts. It says so with the word REPLACES (every id on the rest of that line) or with the sentence of _says_re;
    a number alone or in a shortened id counts only when exactly one task has it; a step of a split chain (its text is a copy of its parent's) and
    a record that says it built only part (_NARROWED_RE) are not read for the sentence. Unreadable records are skipped."""
    index: dict[str, list[str]] = {}
    says = _says_re({str(p.get("label") or "") for p in projects})
    numbers: dict[str, set[str]] | None = None          # built only when a record names a bare number
    for project in projects:
        done = Path(project.get("pipelineDir") or "") / "queue" / "done"
        if not done.is_dir():
            continue
        for path in done.glob("*.json"):
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if ("eplaces" not in text and "REPLACES" not in text) or '"mergedAt"' not in text:
                continue
            try:
                rec = json.loads(text)
            except ValueError:
                continue
            if not isinstance(rec, dict) or not rec.get("mergedAt"):
                continue
            context = rec.get("promptContext") if isinstance(rec.get("promptContext"), dict) else {}
            own = str(rec.get("id") or path.stem)
            raw = str(context.get("rawText") or "")
            named = [tid for tail in _REPLACES_RE.findall(raw) for tid in status.TASK_ID_RE.findall(tail)]
            copied = context.get("decomposedFrom") or _STEP_TITLE_RE.search(str(rec.get("title") or ""))
            if not copied and not _NARROWED_RE.search(raw):
                for listed in says.findall(raw):
                    for shortened, whole in _ID_ONE_RE.findall(listed):
                        ref = shortened or whole
                        if ref[0].isdigit():
                            if numbers is None:
                                numbers = _ids_by_number(projects)
                            found = numbers.get(ref, set())
                            if len(found) != 1:
                                continue
                            ref = next(iter(found))
                        named.append(ref)
            for tid in named:
                if tid != own and own not in index.setdefault(tid, []):
                    index[tid].append(own)
    return index


def sweep(root: Path | None = None, dry_run: bool = True) -> dict:
    """The pass below, run inside one resolve_task scan session: every queue folder is listed once and every record title read once for the whole sweep."""
    with resolve_task.scan_session():
        return _sweep(root, dry_run)


def _sweep(root: Path | None = None, dry_run: bool = True) -> dict:
    """{'dryRun', 'ticked': [{slug, item, why, rule?}], 'undecided': [{slug, item, why}], 'rule_summary': {rule: {count, items: [{slug, item}]}}, 'features': n}. With dry_run nothing is written."""
    out = {"dryRun": bool(dry_run), "ticked": [], "undecided": [], "rule_summary": {}, "features": 0}
    try:
        index = replaced_index(filing.all_projects())
    except filing.FilingError as e:
        out["error"] = str(e)[:300]
        return out
    for feature in store.list_features(root):
        slug = feature["slug"]
        try:
            result = status.sync(slug, root, dry_run=dry_run, replaced_index=index)
        except Exception as e:  # noqa: BLE001 - one broken feature must not stop the sweep; it is listed instead
            out["undecided"].append({"slug": slug, "item": "*", "why": "could not be read: %s" % str(e)[:160]})
            continue
        out["features"] += 1
        ticked = set(result["ticked"])
        for key in result["ticked"]:
            state = result["states"].get(key) or {}
            row = {"slug": slug, "item": key, "why": state.get("reason") or "every piece is done"}
            rule = state.get("rule")
            if rule:
                row["rule"] = rule
                out["rule_summary"].setdefault(rule, {"count": 0, "items": []})
                out["rule_summary"][rule]["count"] += 1
                out["rule_summary"][rule]["items"].append({"slug": slug, "item": key})
            out["ticked"].append(row)
        for key, state in result["states"].items():
            if key in ticked:
                continue
            label = str(state.get("state") or "")
            if label.startswith("replaced:") or label == status.LOST_WORK or label == "missing" or label == "not decided":
                out["undecided"].append({"slug": slug, "item": key, "why": str(state.get("reason") or label)[:300]})
    return out


def main(argv: list[str]) -> int:
    result = sweep(None, dry_run="--write" not in argv)
    if "--json" in argv:
        print(json.dumps(result))
        return 0
    print("Check-off sweep (%s): %d feature(s) read." % ("DRY RUN, nothing written" if result["dryRun"] else "written", result["features"]))
    if result.get("rule_summary"):
        print("\nBy rule:")
        for rule, info in result["rule_summary"].items():
            print("  %s: %d" % (rule, info["count"]))
            for row in info["items"]:
                print("    %s | %s" % (row["slug"][:60], row["item"]))
    for name, title in (("ticked", "Would tick" if result["dryRun"] else "Ticked"), ("undecided", "Not decided (left unticked)")):
        print("\n%s: %d" % (title, len(result[name])))
        for row in result[name]:
            print("  %s | %s | %s" % (row["slug"][:60], row["item"], row["why"][:200]))
    if result.get("error"):
        print("\nerror: %s" % result["error"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
