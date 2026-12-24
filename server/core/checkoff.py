"""The check-off sweep: one pass over every feature that ticks the items that are done but were never logged. Standard library only.

Owner, 2026-12-01: "We need to figure out the hand check off for feature steps that were resolved but not logged. This is a clean up step so
that I can know what is done at a glance." and "The sweep should tick the clear cases itself."

A CLEAR case is ticked: the item's own task has merged (the page had not synced it), or the task was replaced and EVERY replacing task has merged.
The replacing tasks come from two places: the archived record's archive reason ('replaced by <task id>', read by status.replaced_ids), and, because a
record that cannot be archived (a coordinating hub parent) has no such reason, any MERGED task whose own text says it REPLACES this task id
(replaced_index below). Everything else is left unticked and listed with the reason: the replacement is still open, the item is lost work (archived,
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


def replaced_index(projects: list[dict]) -> dict[str, list[str]]:
    """{replaced task id: [merged task ids whose text says they REPLACE it]} over the done folder of every registered project.
    Only a record with a merge time counts, and only ids on the line after the word REPLACES. Unreadable records are skipped."""
    index: dict[str, list[str]] = {}
    for project in projects:
        done = Path(project.get("pipelineDir") or "") / "queue" / "done"
        if not done.is_dir():
            continue
        for path in done.glob("*.json"):
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if "REPLACES" not in text or '"mergedAt"' not in text:
                continue
            try:
                rec = json.loads(text)
            except ValueError:
                continue
            if not isinstance(rec, dict) or not rec.get("mergedAt"):
                continue
            context = rec.get("promptContext") if isinstance(rec.get("promptContext"), dict) else {}
            own = str(rec.get("id") or path.stem)
            for tail in _REPLACES_RE.findall(str(context.get("rawText") or "")):
                for tid in status.TASK_ID_RE.findall(tail):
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
