"""Tests for the 'done by another task' rule in server/core/status.py and the sweep in server/core/checkoff.py (and its route).
Plain unittest; each test has its own temp features folder and pipeline queue, and FEATUREFORGE_PROJECTS points at a temp registry."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist, checkoff, status, store

A = "adhoc-old-piece-one-1796000000001"          # archived: replaced by one merged carry
B = "adhoc-old-piece-two-1796000000002"          # archived: replaced by two tasks, one still open
C = "adhoc-old-piece-three-1796000000003"        # archived: the reason names a task id that does not exist (misspelled)
D = "adhoc-old-piece-four-1796000000004"         # archived with no replacement named: lost work
E = "adhoc-hub-parent-five-1796000000005"        # coordinating hub parent (cannot be archived); a merged task's text says it REPLACES it
F = "adhoc-own-merged-six-1796000000006"         # its own task is merged
G = "adhoc-old-piece-seven-1796000000007"        # archived: replaced by a task that is merged, named twice and with its own id in the reason
CARRY1 = "adhoc-carried-by-hand-one-1796000000101"
CARRY2 = "adhoc-carried-by-hand-two-1796000000102"
OPEN3 = "adhoc-carried-by-hand-three-1796000000103"
CARRY5 = "adhoc-carried-by-hand-five-1796000000105"

CHECKLIST = f"""# Checklist: Thing

- [ ] FF-1 Replaced and merged <!-- task: {A} deps: -->
- [ ] FF-2 Replaced by two, one open <!-- task: {B} deps: -->
- [ ] FF-3 Reason names no real task <!-- task: {C} deps: -->
- [ ] FF-4 Archived, nothing replaced it <!-- task: {D} deps: -->
- [ ] FF-5 Hub parent replaced by a carry <!-- task: {E} deps: -->
- [ ] FF-6 Its own task merged <!-- task: {F} deps: -->
- [ ] FF-7 Replaced, id named twice <!-- task: {G} deps: -->
- [ ] FF-8 Not filed <!-- deps: -->
"""


def archived(reason):
    return {"status": "done", "terminalDisposition": "abandoned", "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked", "reason": reason}}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.pipe = self.tmp / "pipe"
        for s in ("done", "pending", "coordinating", "done/_archived_no_action"):
            (self.pipe / "queue" / s).mkdir(parents=True)
        arch = "done/_archived_no_action"
        self.put(arch, A, archived(f"replaced by {CARRY1}, which is merged"))
        self.put(arch, B, archived(f"parts 1 and 2 replaced by {CARRY2}; part 3 is {OPEN3}"))
        self.put(arch, C, archived("replaced by adhoc-carried-by-hand-misspelled-1796000000999 (merging)"))
        self.put(arch, D, archived("stale: the premise was wrong"))
        self.put("coordinating", E, {"status": "coordinating"})
        self.put("done", F, {"status": "done", "mergedAt": "2026-12-01T01:00:00+00:00"})
        self.put(arch, G, archived(f"replaced by {CARRY1} (see {CARRY1}); this record was {G}"))
        self.put("done", CARRY1, {"id": CARRY1, "status": "done", "mergedAt": "2026-12-01T02:00:00+00:00"})
        self.put("done", CARRY2, {"id": CARRY2, "status": "done", "mergedAt": "2026-12-01T03:00:00+00:00"})
        self.put("pending", OPEN3, {"id": OPEN3, "status": "pending"})
        self.put("done", CARRY5, {"id": CARRY5, "status": "done", "mergedAt": "2026-12-01T04:00:00+00:00",
                                   "promptContext": {"rawText": f"CARRIED BY HAND. It REPLACES hub HUB1021 (record {E}): three levels of hubs.\nA later line names {D} without that word."}})
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]))
        saved = os.environ.get("FEATUREFORGE_PROJECTS")
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        self.addCleanup(lambda: os.environ.__setitem__("FEATUREFORGE_PROJECTS", saved) if saved else os.environ.pop("FEATUREFORGE_PROJECTS", None))
        self.slug = store.create_feature("Thing", "x\nrepo: alpha", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)

    def put(self, state, tid, rec):
        (self.pipe / "queue" / state / f"{tid}.json").write_text(json.dumps(rec))

    def items(self):
        return {i["id"]: i for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))}

    def text(self):
        return store.read_file(self.slug, "checklist.md", self.root)


class LinkRuleTests(Base):
    def test_replaced_ids_reads_only_task_ids_from_the_archive_reason(self):
        self.assertEqual(status.replaced_ids(archived(f"replaced by {CARRY1} and {CARRY2}; again {CARRY1}"), A), [CARRY1, CARRY2])
        self.assertEqual(status.replaced_ids(archived(f"this is {A} itself"), A), [])
        self.assertEqual(status.replaced_ids(archived("replaced by the other one"), A), [])
        self.assertEqual(status.replaced_ids({"history": [{"detail": f"replaced by {CARRY1}"}]}, A), [], "only the archive reason is a link")
        self.assertEqual(status.replaced_ids(archived(f"see HUB0123-02-add-a-thing and {CARRY1}"), A), ["HUB0123-02-add-a-thing", CARRY1])

    def test_the_page_sync_ticks_an_item_whose_replacing_task_merged_and_tags_it(self):
        r = status.sync(self.slug, self.root)
        self.assertEqual(sorted(r["ticked"]), ["FF-1", "FF-6", "FF-7"])
        it = self.items()
        self.assertTrue(it["FF-1"]["ticked"])
        self.assertEqual(it["FF-1"]["meta"]["done-by"], CARRY1)
        self.assertEqual(it["FF-1"]["meta"]["merged"], "2026-12-01T02:00:00Z")
        self.assertEqual(it["FF-1"]["meta"]["task"], A, "the original task tag is kept")
        self.assertEqual(it["FF-7"]["meta"]["done-by"], CARRY1, "named twice, listed once; its own id is not a replacement")
        self.assertNotIn("done-by", it["FF-6"]["meta"], "an item whose own task merged is an ordinary merge")
        self.assertEqual(r["states"]["FF-1"]["state"], "done by another task")
        self.assertEqual(r["states"]["FF-1"]["replacedBy"], [CARRY1])
        self.assertEqual(r["ticked_by_reason"].get("replaced"), 2)

    def test_replaced_by_several_tasks_stays_open_until_all_merged(self):
        r = status.sync(self.slug, self.root)
        self.assertFalse(self.items()["FF-2"]["ticked"])
        self.assertEqual(r["states"]["FF-2"]["state"], "replaced: 1 of 2 parts merged")
        self.assertIn(OPEN3, r["states"]["FF-2"]["reason"])
        self.assertNotIn("lost", r["states"]["FF-2"], "a replaced task is not lost work")
        self.put("done", OPEN3, {"id": OPEN3, "status": "done", "mergedAt": "2026-12-01T06:00:00+00:00"})
        (self.pipe / "queue" / "pending" / f"{OPEN3}.json").unlink()
        r = status.sync(self.slug, self.root)
        self.assertEqual(r["ticked"], ["FF-2"])
        it = self.items()["FF-2"]
        self.assertEqual((it["meta"]["done-by"], it["meta"]["merged"]), (f"{CARRY2},{OPEN3}", "2026-12-01T06:00:00Z"))

    def test_a_reason_that_names_no_existing_task_or_no_task_at_all_stays_lost_work(self):
        r = status.sync(self.slug, self.root)
        for key in ("FF-3", "FF-4"):
            self.assertFalse(self.items()[key]["ticked"])
            self.assertEqual(r["states"][key]["state"], status.LOST_WORK)
            self.assertNotIn("replacedBy", r["states"][key])

    def test_the_page_sync_alone_does_not_tick_the_hub_parent_and_dry_run_writes_nothing(self):
        before = self.text()
        r = status.sync(self.slug, self.root, dry_run=True)
        self.assertEqual(sorted(r["ticked"]), ["FF-1", "FF-6", "FF-7"])
        self.assertEqual(self.text(), before)
        self.assertFalse((self.root / ".timing.jsonl").exists())
        self.assertNotIn("FF-5", status.sync(self.slug, self.root)["ticked"])


class SweepTests(Base):
    def test_the_index_holds_only_ids_on_the_line_after_replaces_in_a_merged_task(self):
        self.put("pending", "adhoc-not-merged-yet-1796000000201", {"id": "adhoc-not-merged-yet-1796000000201", "promptContext": {"rawText": f"It REPLACES {A}"}})
        self.put("done", "adhoc-done-no-merge-1796000000202", {"id": "adhoc-done-no-merge-1796000000202", "status": "done", "promptContext": {"rawText": f"It REPLACES {A}"}})
        self.put("done", "adhoc-merge-time-empty-1796000000204", {"id": "adhoc-merge-time-empty-1796000000204", "status": "done", "mergedAt": None, "promptContext": {"rawText": f"It REPLACES {A}"}})
        self.put("done", "adhoc-lowercase-1796000000203", {"id": "adhoc-lowercase-1796000000203", "mergedAt": "2026-12-01T04:00:00+00:00", "promptContext": {"rawText": f"this replaces {A} in spirit"}})
        index = checkoff.replaced_index([{"pipelineDir": str(self.pipe)}, {"pipelineDir": str(self.tmp / "nowhere")}])
        self.assertEqual(index, {E: [CARRY5]})

    def test_dry_run_lists_what_would_tick_and_what_is_undecided_and_writes_nothing(self):
        before = self.text()
        r = checkoff.sweep(self.root, dry_run=True)
        self.assertEqual(r["dryRun"], True)
        self.assertEqual(sorted(x["item"] for x in r["ticked"]), ["FF-1", "FF-5", "FF-6", "FF-7"])
        self.assertEqual({x["item"]: x["why"] for x in r["ticked"]}["FF-5"], f"done by {CARRY5} (merged)")
        undecided = {x["item"]: x["why"] for x in r["undecided"]}
        self.assertEqual(sorted(undecided), ["FF-2", "FF-3", "FF-4"])
        self.assertIn("1 of 2 parts merged", undecided["FF-2"])
        self.assertIn(status.LOST_WORK, undecided["FF-3"])
        self.assertEqual(r["features"], 1)
        self.assertEqual(self.text(), before)

    def test_the_sweep_ticks_the_clear_cases_itself_and_a_second_run_ticks_nothing_more(self):
        r = checkoff.sweep(self.root, dry_run=False)
        self.assertEqual(sorted(x["item"] for x in r["ticked"]), ["FF-1", "FF-5", "FF-6", "FF-7"])
        it = self.items()
        self.assertEqual([k for k in sorted(it) if it[k]["ticked"]], ["FF-1", "FF-5", "FF-6", "FF-7"])
        self.assertEqual(it["FF-5"]["meta"]["done-by"], CARRY5)
        for key in ("FF-2", "FF-3", "FF-4", "FF-8"):
            self.assertFalse(it[key]["ticked"])
        again = checkoff.sweep(self.root, dry_run=False)
        self.assertEqual(again["ticked"], [])
        self.assertEqual(sorted(x["item"] for x in again["undecided"]), ["FF-2", "FF-3", "FF-4"])

    def test_an_unreadable_registry_is_reported_and_nothing_is_ticked(self):
        os.environ["FEATUREFORGE_PROJECTS"] = str(self.tmp / "missing.json")
        before = self.text()
        r = checkoff.sweep(self.root, dry_run=False)
        self.assertTrue(r.get("error"))
        self.assertEqual((r["ticked"], self.text()), ([], before))

    def test_noop_with_empty_draft_is_not_a_clear_case(self):
        """A noop whose history says 'produced no diff' or 'outcome=unclassified' is NOT a clear case."""
        noop_id = "adhoc-ff-4-docs-and-tests-1796122560643"
        self.put("done", noop_id, {
            "id": noop_id,
            "status": "done",
            "terminalDisposition": "noop",
            "history": [
                {"stage": "noop", "detail": "outcome=unclassified: adhoc agentic draft produced no diff"},
                {"stage": "applied", "detail": "adhoc agentic draft produced no diff"},
            ],
            "resolution": "needs-human-decision",
            "implementResponse": "",
        })
        # Add an item that points to this task
        checklist_text = self.text() + f"\n- [ ] FF-99 Noop empty draft <!-- task: {noop_id} -->"
        store.write_file(self.slug, "checklist.md", checklist_text, self.root)
        r = checkoff.sweep(self.root, dry_run=True)
        undecided_items = {x["item"] for x in r["undecided"]}
        self.assertIn("FF-99", undecided_items, "noop with empty draft should be in undecided")
        ff99_why = next(x["why"] for x in r["undecided"] if x["item"] == "FF-99")
        self.assertIn("draft was empty", ff99_why)
        self.assertNotIn("FF-99", [x["item"] for x in r["ticked"]], "should NOT be ticked")

    def test_noop_with_valid_resolution_is_a_clear_case(self):
        """A noop with resolution='no-changes-needed' and a non-empty implementResponse IS a clear case."""
        noop_id = "adhoc-valid-noop-1796122560700"
        self.put("done", noop_id, {
            "id": noop_id,
            "status": "done",
            "terminalDisposition": "noop",
            "resolution": "no-changes-needed",
            "implementResponse": "The feature was not needed because the upstream API changed.",
            "history": [],
        })
        checklist_text = self.text() + f"\n- [ ] FF-98 Valid noop <!-- task: {noop_id} -->"
        store.write_file(self.slug, "checklist.md", checklist_text, self.root)
        r = checkoff.sweep(self.root, dry_run=True)
        ticked_items = {x["item"] for x in r["ticked"]}
        self.assertIn("FF-98", ticked_items, "valid noop should be ticked")
        ff98_why = next(x["why"] for x in r["ticked"] if x["item"] == "FF-98")
        self.assertIn("no change needed", ff98_why)

    def test_noop_with_empty_implement_response_is_not_a_clear_case(self):
        """A noop with resolution='no-changes-needed' but empty implementResponse is NOT a clear case."""
        noop_id = "adhoc-empty-response-1796122560800"
        self.put("done", noop_id, {
            "id": noop_id,
            "status": "done",
            "terminalDisposition": "noop",
            "resolution": "no-changes-needed",
            "implementResponse": "",
            "history": [],
        })
        checklist_text = self.text() + f"\n- [ ] FF-97 Empty response <!-- task: {noop_id} -->"
        store.write_file(self.slug, "checklist.md", checklist_text, self.root)
        r = checkoff.sweep(self.root, dry_run=True)
        undecided_items = {x["item"] for x in r["undecided"]}
        self.assertIn("FF-97", undecided_items, "noop with empty response should be in undecided")
        ff97_why = next(x["why"] for x in r["undecided"] if x["item"] == "FF-97")
        self.assertIn("draft was empty", ff97_why)


try:
    from server import app as appmod
except ImportError:
    appmod = None


@unittest.skipIf(appmod is None, "flask is not installed")
class SweepRouteTests(Base):
    def test_the_route_defaults_to_a_dry_run_and_ticks_only_when_told(self):
        client = appmod.create_app(self.root).test_client()
        before = self.text()
        r = client.post("/api/features/sweep", json={}).get_json()
        self.assertEqual((r["dryRun"], len(r["ticked"]), self.text()), (True, 4, before))
        self.assertEqual(client.post("/api/features/sweep", json={"dryRun": "no"}).status_code, 400)
        self.assertEqual(self.text(), before)
        r = client.post("/api/features/sweep", json={"dryRun": False}).get_json()
        self.assertEqual((r["dryRun"], len(r["ticked"])), (False, 4))
        self.assertTrue(self.items()["FF-1"]["ticked"])


if __name__ == "__main__":
    unittest.main()


class ExactLookupTests(Base):
    """A task id read from an archive reason is looked up EXACTLY: the truncated-id resolver is slow (it reads every record of every project: opening
    one feature took 9.5 s on 2026-12-01 because one reason held a misspelled id) and may return a different task."""

    def test_a_misspelled_id_in_a_reason_finds_nothing_even_when_a_real_merged_task_has_it_as_a_prefix(self):
        near = "adhoc-carried-by-hand-misspelled-1796000000999"              # the id FF-3's reason names; no such record
        self.put("done", near + "0-longer", {"id": near + "0-longer", "status": "done", "mergedAt": "2026-12-01T02:00:00+00:00", "title": near})
        r = status.sync(self.slug, self.root)
        self.assertNotIn("FF-3", r["ticked"])
        self.assertEqual(r["states"]["FF-3"]["state"], status.LOST_WORK)

    def test_the_resolver_is_never_called_for_replacing_ids_but_still_is_for_an_items_own_truncated_id(self):
        from server.core import resolve_task
        calls = []
        real = resolve_task.resolveTaskId

        def spy(pipeline_dir, stored_id):
            calls.append(stored_id)
            return real(pipeline_dir, stored_id)
        resolve_task.resolveTaskId = spy
        self.addCleanup(lambda: setattr(resolve_task, "resolveTaskId", real))
        status.sync(self.slug, self.root)
        self.assertEqual(calls, [], "every item's own id is found exactly and no replacing id goes to the resolver")
        self.assertEqual(status.find_task(str(self.pipe), "adhoc-nowhere-1796000000888", exact=True), (None, None))
        self.assertEqual(calls, [])
        status.find_task(str(self.pipe), "adhoc-nowhere-1796000000888")
        self.assertEqual(calls, ["adhoc-nowhere-1796000000888"], "the default lookup keeps its fallback")


class StepCatchUpTests(Base):
    """A step whose pieces are all ticked is ticked on ANY sync, not only in the run that ticked its last piece."""

    STEPS = """# Checklist: Thing

- [ ] FF-1 Step, every piece merged earlier <!-- premium: true deps: -->
  - [x] 1a First <!-- task: adhoc-s-one-1796000000301 merged: 2026-11-30T10:00:00Z -->
  - [x] 1b Second <!-- task: adhoc-s-two-1796000000302 merged: 2026-11-30T12:30:00Z -->
- [ ] FF-2 Step, one piece open <!-- deps: -->
  - [x] 2a First <!-- task: adhoc-s-three-1796000000303 merged: 2026-11-30T10:00:00Z -->
  - [ ] 2b Second
- [ ] FF-3 Step, pieces ticked by hand <!-- deps: -->
  - [x] 3a Only <!-- manual: true superseded: done outside marked: 2026-12-01T06:00:00Z -->
- [ ] FF-4 Plain open item <!-- deps: -->
- [x] FF-5 Step already ticked <!-- merged: 2026-11-29T00:00:00Z deps: -->
  - [x] 5a Only <!-- merged: 2026-11-29T00:00:00Z -->
"""

    def setUp(self):
        super().setUp()
        store.write_file(self.slug, "checklist.md", self.STEPS, self.root)
        for tid in ("adhoc-s-one-1796000000301", "adhoc-s-two-1796000000302", "adhoc-s-three-1796000000303"):
            self.put("done", tid, {"id": tid, "status": "done", "mergedAt": "2026-11-30T10:00:00+00:00"})

    def test_a_step_with_every_piece_already_ticked_is_ticked_with_the_newest_piece_time(self):
        r = status.sync(self.slug, self.root)
        self.assertEqual(sorted(r["ticked"]), ["FF-1", "FF-3"])
        it = self.items()
        self.assertTrue(it["FF-1"]["ticked"])
        self.assertEqual(it["FF-1"]["meta"]["merged"], "2026-11-30T12:30:00Z")
        self.assertNotIn("manual", it["FF-1"]["meta"])
        self.assertTrue(it["FF-3"]["ticked"])
        self.assertEqual(it["FF-3"]["meta"].get("manual"), "true", "a step finished by hand marks is a hand tick, with no merge time")
        self.assertNotIn("merged", it["FF-3"]["meta"])
        self.assertFalse(it["FF-2"]["ticked"])
        self.assertFalse(it["FF-4"]["ticked"])
        self.assertEqual(it["FF-5"]["meta"]["merged"], "2026-11-29T00:00:00Z", "a step that is already ticked is not touched")
        self.assertEqual(status.sync(self.slug, self.root)["ticked"], [], "a second sync ticks nothing more")

    def test_dry_run_reports_the_step_and_writes_nothing(self):
        before = self.text()
        self.assertEqual(sorted(status.sync(self.slug, self.root, dry_run=True)["ticked"]), ["FF-1", "FF-3"])
        self.assertEqual(self.text(), before)
