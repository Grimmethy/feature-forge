"""Tests for the 'done by another task' rule in server/core/status.py and the sweep in server/core/checkoff.py (and its route).
Plain unittest; each test has its own temp features folder and pipeline queue, and FEATUREFORGE_PROJECTS points at a temp registry."""
import json
import os
import subprocess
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


# A replacement CHAIN (2026-12-08, dispatch-queue FF-12): the item's task was retired with its hub and the hub worker re-filed the goal; the
# re-file was then archived 'replaced by' a hand carry that merged. The archive reasons are copied from the real records' wording.
HUBORIG = "adhoc-ff-12-lanes-claim-only-1796721512682"
REFILE = "adhoc-re-filed-hub1311-ff-12-lanes-claim-1796743142910"
PIECE2 = "HUB1311-02-rewrite-local-worker-sh-lane-tick"
CARRYK = "adhoc-carried-by-hand-ff-12-lanes-claim-1796748616152"
OPENY = "adhoc-open-replacement-1796000000201"
OPENX = "adhoc-replaced-by-open-1796000000202"
CYC1 = "adhoc-cycle-one-1796000000301"
CYC2 = "adhoc-cycle-two-1796000000302"
MIDX = "adhoc-middle-start-1796000000401"
MIDY = "adhoc-middle-step-1796000000402"

CHAIN_CHECKLIST = f"""# Checklist: Chain

- [ ] FF-1 Retired with its hub, re-filed, the re-file carried and merged <!-- task: {HUBORIG} deps: -->
- [ ] FF-2 Replaced by a task that is still open <!-- task: {OPENX} deps: -->
- [ ] FF-3 Two archived records that name each other <!-- task: {CYC1} deps: -->
- [ ] FF-4 Replaced by an archived task whose own replacement does not exist <!-- task: {MIDX} deps: -->
"""


def retired_with_hub():
    return f"hub worker: goal re-filed as {REFILE}; the first piece that is not built ({PIECE2}) is still blocked after 2 automatic attempt(s) and"


class ChainTests(Base):
    def setUp(self):
        super().setUp()
        arch = "done/_archived_no_action"
        self.put(arch, HUBORIG, archived(retired_with_hub()))
        self.put(arch, PIECE2, archived(retired_with_hub()))
        self.put(arch, REFILE, archived(f"replaced by hand carry {CARRYK} (merged 71e17ac35, 2026-12-08 17:07Z); this record failed twice"))
        self.put("done", CARRYK, {"id": CARRYK, "status": "done", "mergedAt": "2026-12-08T17:07:28+00:00"})
        self.put(arch, OPENX, archived(f"replaced by {OPENY}"))
        self.put("pending", OPENY, {"id": OPENY, "status": "pending"})
        self.put(arch, CYC1, archived(f"replaced by {CYC2}"))
        self.put(arch, CYC2, archived(f"replaced by {CYC1}"))
        self.put(arch, MIDX, archived(f"replaced by {MIDY}"))
        self.put(arch, MIDY, archived("replaced by adhoc-carried-by-hand-misspelled-1796000000998"))
        self.chain = store.create_feature("Chain", "x\nrepo: alpha", self.root)
        store.write_file(self.chain, "checklist.md", CHAIN_CHECKLIST, self.root)

    def chain_items(self):
        return {i["id"]: i for i in checklist.items(checklist.parse(store.read_file(self.chain, "checklist.md", self.root)))}

    def test_the_hub_workers_re_filed_wording_names_the_re_file_and_the_piece(self):
        self.assertEqual(status.replaced_ids(archived(retired_with_hub()), HUBORIG), [REFILE, PIECE2])
        self.assertEqual(status.replaced_ids(archived(retired_with_hub()), PIECE2), [REFILE], "a piece does not name itself")

    def test_a_chain_ticks_when_its_end_merged_and_names_the_end(self):
        r = status.sync(self.chain, self.root)
        self.assertIn("FF-1", r["ticked"])
        it = self.chain_items()["FF-1"]
        self.assertEqual(it["meta"]["done-by"], CARRYK, "the leaf is named, not the archived steps in between")
        self.assertEqual(it["meta"]["merged"], "2026-12-08T17:07:28Z")
        self.assertEqual(r["states"]["FF-1"]["replacedBy"], [CARRYK])

    def test_a_chain_whose_end_is_still_open_does_not_tick(self):
        self.put("pending", CARRYK, {"id": CARRYK, "status": "pending"})
        (self.pipe / "queue" / "done" / f"{CARRYK}.json").unlink()
        r = status.sync(self.chain, self.root)
        self.assertNotIn("FF-1", r["ticked"])
        self.assertEqual(r["states"]["FF-1"]["state"], "replaced: 0 of 1 parts merged")
        self.assertIn(CARRYK, r["states"]["FF-1"]["reason"])

    def test_replaced_by_an_open_task_stays_open(self):
        r = status.sync(self.chain, self.root)
        self.assertNotIn("FF-2", r["ticked"])
        self.assertEqual(r["states"]["FF-2"]["state"], "replaced: 0 of 1 parts merged")
        self.assertIn(OPENY, r["states"]["FF-2"]["reason"])

    def test_two_records_that_name_each_other_do_not_loop_and_do_not_tick(self):
        r = status.sync(self.chain, self.root)
        self.assertNotIn("FF-3", r["ticked"])
        self.assertFalse(self.chain_items()["FF-3"]["ticked"])

    def test_a_step_whose_replacement_does_not_exist_is_an_open_end(self):
        r = status.sync(self.chain, self.root)
        self.assertNotIn("FF-4", r["ticked"])
        self.assertEqual(r["states"]["FF-4"]["state"], "replaced: 0 of 1 parts merged")
        self.assertIn(MIDY, r["states"]["FF-4"]["reason"])

    def test_a_chain_longer_than_the_cap_stops_at_the_cap_and_does_not_tick(self):
        ids = ["adhoc-long-chain-%d-17960000005%02d" % (i, i) for i in range(status.REPLACEMENT_DEPTH + 2)]
        arch = "done/_archived_no_action"
        for a, b in zip(ids, ids[1:]):
            self.put(arch, a, archived(f"replaced by {b}"))
        self.put("done", ids[-1], {"id": ids[-1], "status": "done", "mergedAt": "2026-12-08T18:00:00+00:00"})
        projects = [{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]
        rec = archived(f"replaced by {ids[0]}")
        repl = status._replacement(rec, "adhoc-long-chain-start-1796000000599", projects, "alpha")
        self.assertIsNone(repl["stamp"], "a chain past the cap is not followed to its merged end")
        self.assertEqual(repl["open"], [ids[status.REPLACEMENT_DEPTH - 1]])
        ids2 = ids[-3:]
        repl2 = status._replacement(archived(f"replaced by {ids2[0]}"), "adhoc-long-chain-start-1796000000598", projects, "alpha")
        self.assertEqual((repl2["done"], repl2["stamp"]), ([ids[-1]], "2026-12-08T18:00:00Z"), "a short chain reaches its merged end")

    def test_the_sweep_index_is_followed_at_every_step(self):
        idx = {REFILE: [CARRYK]}
        self.put("done/_archived_no_action", REFILE, archived("needs rework"))
        projects = [{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]
        rec = archived(f"goal re-filed as {REFILE}")
        self.assertEqual(status._replacement(rec, HUBORIG, projects, "alpha")["open"], [REFILE], "without the index the re-file is an open end")
        self.assertEqual(status._replacement(rec, HUBORIG, projects, "alpha", (), idx)["done"], [CARRYK], "the index names what replaced the re-file")


    def test_two_steps_that_name_the_same_end_list_it_once(self):
        a, b, c = "adhoc-diamond-a-1796000000701", "adhoc-diamond-b-1796000000702", "adhoc-diamond-c-1796000000703"
        arch = "done/_archived_no_action"
        self.put(arch, a, archived(f"replaced by {b}"))
        self.put(arch, b, archived(f"replaced by {c}"))
        self.put("done", c, {"id": c, "status": "done", "mergedAt": "2026-12-08T19:00:00+00:00"})
        projects = [{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]
        repl = status._replacement(archived(f"replaced by {a} and {b}"), "adhoc-diamond-top-1796000000700", projects, "alpha")
        self.assertEqual((repl["ids"], repl["done"], repl["open"]), ([c], [c], []), "the shared end is counted once")

    def test_the_sweep_follows_a_step_that_only_a_merged_tasks_replaces_line_explains(self):
        self.put("done/_archived_no_action", REFILE, archived("needs rework"))
        self.put("done", CARRYK, {"id": CARRYK, "status": "done", "mergedAt": "2026-12-08T17:07:28+00:00",
                                   "promptContext": {"rawText": f"CARRIED BY HAND. It REPLACES {REFILE}."}})
        r = checkoff.sweep(self.root, dry_run=True)
        self.assertIn(("chain", "FF-1"), [(x["slug"], x["item"]) for x in r["ticked"]])
        self.assertFalse(self.chain_items()["FF-1"]["ticked"], "a dry run writes nothing")

class SaysTests(Base):
    """'replaces <id>' in ordinary words: a claim ticks, a mention does not (forms read off the stored records, 2027-01-02)."""
    CARRY = "adhoc-carried-in-words-1796000000301"

    def carry(self, text, **extra):
        rec = {"id": self.CARRY, "status": "done", "mergedAt": "2026-12-02T00:00:00+00:00", "promptContext": {"rawText": text}}
        for k, v in extra.items():
            rec[k] = dict(rec[k], **v) if isinstance(v, dict) else v
        self.put("done", self.CARRY, rec)

    def named(self):
        return sorted(k for k, v in checkoff.replaced_index(checkoff.filing.all_projects()).items() if self.CARRY in v)

    def test_the_claims_name_the_replaced_task(self):
        for text in (f"Replaces {D}, which must not merge.",
                     f"CARRIED BY HAND. This record replaces the lane task {D}.",
                     f"Repo: alpha. Replaces alpha {D} (FF-3 of the entry)",
                     f"owner's yes. This replaces the pending friction record `{D}`.",
                     f"Files: a.py\nIt also replaces the queued task {D}, whose text lacks it.",
                     f"/ Replaces FF-3 task {D}",
                     f"Row 12 of the friction run; this carry replaces {D}.",
                     "This record replaces the lane task 1796000000004.",
                     "Replaces adhoc-old-...-1796000000004 (refused three times)."):
            with self.subTest(text=text):
                self.carry(text)
                self.assertEqual(self.named(), [D])

    def test_several_named_tasks_are_all_read(self):
        self.carry(f"This replaces the lane record {A}, {B} and 1796000000004.")
        self.assertEqual(self.named(), sorted([A, B, D]))

    def test_a_mention_names_nothing(self):
        for text in (f"Related: {D}.",
                     f"The previous attempt on branch agent/{D} may be read.",
                     f"lane task {D} (archived, carried by hand).",
                     f"Nothing replaces {D} yet.",
                     f"This does not replace {D}.",
                     f"The page says done when a carry replaces {D}.",
                     f"This replaces part of the pending record {D}.",
                     f"This replaces part 1 of {D}.",
                     f"This replaces step 2 of {D}.",
                     f"This replaces the branch of {D}.",
                     f"This replaces nothing; it is the build for {D}.",
                     f"This record replaces the old helper. See {D}.",
                     "This replaces the lane task 1796000000999.",
                     f"This replaces the lane task {D[:-14]}."):
            with self.subTest(text=text):
                self.carry(text)
                self.assertEqual(self.named(), [])

    def test_a_record_that_says_it_built_only_part_claims_nothing(self):
        for text in (f"This record replaces the lane task {D}.\n\nNOT in this task: Allow and Deny approvals.",
                     f"This record replaces the lane task {D} for the slice below."):
            with self.subTest(text=text):
                self.carry(text)
                self.assertEqual(self.named(), [])

    def test_a_step_of_a_chain_carries_its_parent_text_and_claims_nothing(self):
        text = f"This record replaces the lane task {D}."
        self.carry(text, promptContext={"decomposedFrom": "adhoc-parent-1796000000302"})
        self.assertEqual(self.named(), [])
        self.carry(text, title="Do the thing (step 1 of 3)")
        self.assertEqual(self.named(), [])

    def test_a_number_two_tasks_share_names_nothing(self):
        self.put("pending", "adhoc-twin-1796000000004", {"id": "adhoc-twin-1796000000004"})
        self.carry("This record replaces the lane task 1796000000004.")
        self.assertEqual(self.named(), [])

    def test_the_sweep_ticks_the_item_and_a_mention_ticks_nothing(self):
        self.carry(f"Related: {D}.")
        self.assertNotIn("FF-4", [r["item"] for r in checkoff.sweep(self.root, dry_run=True)["ticked"]])
        self.carry(f"This record replaces the lane task {D}.")
        checkoff.sweep(self.root, dry_run=False)
        self.assertEqual(self.items()["FF-4"]["ticked"], True)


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

    def test_a_noop_whose_real_record_key_adhocResolution_says_decide_or_decompose_is_not_a_clear_case(self):
        """The real record shape (agent-manager queue/done/adhoc-ff-4-docs-and-tests-1796122560643.json): resolution is None, the answer is in adhocResolution,
        the draft has a response text and no 'produced no diff' history, so only the resolution can say nothing was built."""
        for n, res in enumerate(("needs-human-decision", "decompose")):
            noop_id = f"adhoc-real-shape-{res}-17961225608{n}0"
            self.put("done", noop_id, {
                "id": noop_id, "status": "done", "terminalDisposition": "noop",
                "resolution": None, "adhocResolution": res,
                "implementResponse": "A long answer text that is not empty.",
                "history": [{"stage": "noop", "detail": "the lane answered with a question"}],
            })
            item = 90 + n
            store.write_file(self.slug, "checklist.md", self.text() + f"\n- [ ] FF-{item} Real shape {res} <!-- task: {noop_id} -->", self.root)
        r = checkoff.sweep(self.root, dry_run=True)
        undecided = {x["item"]: x["why"] for x in r["undecided"]}
        for item in ("FF-90", "FF-91"):
            self.assertIn(item, undecided)
            self.assertIn("draft was empty", undecided[item])
            self.assertNotIn(item, [x["item"] for x in r["ticked"]])

    def test_the_older_resolution_key_still_counts_as_a_fallback(self):
        noop_id = "adhoc-old-key-1796122560991"
        self.put("done", noop_id, {"id": noop_id, "status": "done", "terminalDisposition": "noop", "resolution": "decompose",
                                   "implementResponse": "Some text.", "history": []})
        store.write_file(self.slug, "checklist.md", self.text() + f"\n- [ ] FF-93 Old key <!-- task: {noop_id} -->", self.root)
        r = checkoff.sweep(self.root, dry_run=True)
        self.assertIn("FF-93", {x["item"] for x in r["undecided"]})

    def test_a_noop_with_adhocResolution_no_changes_needed_and_a_response_is_still_ticked(self):
        noop_id = "adhoc-real-shape-valid-1796122560990"
        self.put("done", noop_id, {
            "id": noop_id, "status": "done", "terminalDisposition": "noop",
            "resolution": None, "adhocResolution": "no-changes-needed",
            "implementResponse": "The feature was not needed because the upstream API changed.", "history": [],
        })
        store.write_file(self.slug, "checklist.md", self.text() + f"\n- [ ] FF-92 Real shape valid <!-- task: {noop_id} -->", self.root)
        r = checkoff.sweep(self.root, dry_run=True)
        self.assertIn("FF-92", {x["item"] for x in r["ticked"]})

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


# --- pytest-style tests for archive rules and sweep summary (use tmp_path) ---

import pytest


@pytest.fixture
def archive_features(tmp_path):
    """A temp features dir with one item per archive rule, plus a lost-work item."""
    pipe = tmp_path / "pipe"
    for s in ("done", "pending", "coordinating", "done/_archived_no_action"):
        (pipe / "queue" / s).mkdir(parents=True)
    arch = pipe / "queue" / "done" / "_archived_no_action"

    # Owner-drop: archived with owner-drop reason, no replacement
    owner_reason = "owner dropped: the work is no longer needed"
    owner_task = "adhoc-owner-drop-1796000000001"
    arch.joinpath(f"{owner_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked", "reason": owner_reason}})
    )

    # Owner-drop with an open replacement: should NOT tick
    owner_open_reason = "owner dropped: replaced by adhoc-owner-open-1796000000002"
    owner_open_task = "adhoc-owner-open-1796000000003"
    arch.joinpath(f"{owner_open_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked", "reason": owner_open_reason}})
    )
    # The replacement is open (pending)
    pipe.joinpath("queue/pending/adhoc-owner-open-1796000000002.json").write_text(
        json.dumps({"id": "adhoc-owner-open-1796000000002", "status": "pending"})
    )

    # SHA ancestor: archived with a sha in reason, sha IS an ancestor of HEAD
    sha_ancestor_task = "adhoc-sha-ancestor-1796000000004"
    arch.joinpath(f"{sha_ancestor_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "replaced by commit a" + "b" * 38}})  # 40 hex chars
    )

    # SHA not ancestor: archived with a sha in reason, sha is NOT an ancestor
    sha_no_task = "adhoc-sha-no-1796000000005"
    arch.joinpath(f"{sha_no_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "replaced by commit c" + "d" * 38}})  # 40 hex chars
    )

    # Prefix: one merged match
    prefix_one_task = "adhoc-prefix-one-1796000000006"
    arch.joinpath(f"{prefix_one_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "replaced by HUB0127-abc"}})
    )
    # The merged match (done state, has mergedAt)
    pipe.joinpath("queue/done/adhoc-prefix-merged-1796000000007.json").write_text(
        json.dumps({"id": "adhoc-prefix-merged-1796000000007", "status": "done",
                    "mergedAt": "2026-12-01T06:00:00+00:00"})
    )

    # Prefix: two matches, only one merged -> undecided
    prefix_two_task = "adhoc-prefix-two-1796000000008"
    arch.joinpath(f"{prefix_two_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "replaced by HUB0127-xyz"}})
    )
    pipe.joinpath("queue/done/adhoc-prefix-merged-1796000000009.json").write_text(
        json.dumps({"id": "adhoc-prefix-merged-1796000000009", "status": "done",
                    "mergedAt": "2026-12-01T06:00:00+00:00"})
    )
    pipe.joinpath("queue/pending/adhoc-prefix-open-1796000000010.json").write_text(
        json.dumps({"id": "adhoc-prefix-open-1796000000010", "status": "pending"})
    )

    # Unexplained: archived with no useful reason
    unex_task = "adhoc-unex-1796000000011"
    arch.joinpath(f"{unex_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "some unhelpful note"}})
    )

    # Projects registry
    reg = tmp_path / "projects.json"
    reg.write_text(json.dumps([{"repoRoot": str(tmp_path / "repo"), "pipelineDir": str(pipe),
                                 "domainsPath": "x", "label": "alpha"}]))

    # Create a git repo so sha_candidates can run merge-base
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo").joinpath("README").write_text("initial\n")
    r = subprocess.run(["git", "-C", str(tmp_path / "repo"), "init"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(["git", "-C", str(tmp_path / "repo"), "config", "user.email", "t@t"], capture_output=True)
    r = subprocess.run(["git", "-C", str(tmp_path / "repo"), "config", "user.name", "t"], capture_output=True)
    r = subprocess.run(["git", "-C", str(tmp_path / "repo"), "add", "README"], capture_output=True)
    r = subprocess.run(["git", "-C", str(tmp_path / "repo"), "commit", "-m", "init"],
                       capture_output=True, text=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    assert r.returncode == 0, r.stderr
    # Make the sha in the reason an ancestor of HEAD
    # We need to find the commit hash of the initial commit
    r = subprocess.run(["git", "-C", str(tmp_path / "repo"), "rev-parse", "HEAD"], capture_output=True, text=True)
    initial_sha = r.stdout.strip()
    # The reason for sha_ancestor_task uses a + b*38 = 'a' + 38*'b' = 40 chars, all 'b' except first 'a'
    # Let's use the actual initial_sha for the ancestor case
    # Actually, let's just use a simple approach: make the sha in the reason match the initial commit
    # For the ancestor case, we need the sha to be an ancestor of HEAD
    # Let's just use the initial commit sha
    fake_sha_ancestor = initial_sha  # this is an ancestor of HEAD (it IS HEAD's parent or HEAD itself)
    fake_sha_no = "e" * 40  # definitely not in the repo

    # Rewrite the archive records with real shas
    arch.joinpath(f"{sha_ancestor_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "replaced by commit " + fake_sha_ancestor}})
    )
    arch.joinpath(f"{sha_no_task}.json").write_text(
        json.dumps({"status": "done", "terminalDisposition": "abandoned",
                    "manualArchive": {"at": "2026-12-01T05:00:00+00:00", "from": "blocked",
                                     "reason": "replaced by commit " + fake_sha_no}})
    )

    return tmp_path


def test_owner_drop_no_replacement_ticks_with_owner_label(archive_features):
    """Owner-drop with no replacement is ticked with the 'dropped by the owner' label."""
    tmp = archive_features
    pipe = tmp / "pipe"
    # Set up FEATUREFORGE_PROJECTS
    reg = tmp / "projects.json"
    saved = os.environ.get("FEATUREFORGE_PROJECTS")
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    try:
        slug = store.create_feature("Thing", "x\nrepo: alpha", tmp / "features")
        # Create a checklist with an item whose task is the owner-drop archived task
        owner_task = "adhoc-owner-drop-1796000000001"
        checklist_text = f"- [ ] FF-1 Owner drop <!-- task: {owner_task} deps: -->\n"
        store.write_file(slug, "checklist.md", checklist_text, tmp / "features")
        r = status.sync(slug, tmp / "features")
        assert "FF-1" in r["ticked"], f"expected FF-1 to tick, states: {r['states'].get('FF-1')}"
        assert r["states"]["FF-1"]["state"].startswith("dropped by the owner: "), \
            f"expected owner label, got: {r['states']['FF-1']['state']}"
        assert r["states"]["FF-1"]["rule"] == "owner"
    finally:
        if saved:
            os.environ["FEATUREFORGE_PROJECTS"] = saved
        else:
            os.environ.pop("FEATUREFORGE_PROJECTS", None)


def test_owner_drop_with_open_replacement_not_ticked(archive_features):
    """Owner-drop plus an open full-id replacement is not ticked."""
    tmp = archive_features
    pipe = tmp / "pipe"
    reg = tmp / "projects.json"
    saved = os.environ.get("FEATUREFORGE_PROJECTS")
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    try:
        slug = store.create_feature("Thing", "x\nrepo: alpha", tmp / "features")
        owner_task = "adhoc-owner-open-1796000000003"
        checklist_text = f"- [ ] FF-1 Owner drop with open replacement <!-- task: {owner_task} deps: -->\n"
        store.write_file(slug, "checklist.md", checklist_text, tmp / "features")
        r = status.sync(slug, tmp / "features")
        assert "FF-1" not in r["ticked"], f"FF-1 should not tick, states: {r['states'].get('FF-1')}"
        # The state should reflect the open replacement
        state = r["states"]["FF-1"]["state"]
        assert "replaced:" in state or state == status.LOST_WORK, \
            f"expected replaced or lost work state, got: {state}"
    finally:
        if saved:
            os.environ["FEATUREFORGE_PROJECTS"] = saved
        else:
            os.environ.pop("FEATUREFORGE_PROJECTS", None)


def test_sha_ancestor_ticks_and_non_ancestor_stays_lost_work(archive_features):
    """A sha that is an ancestor is ticked and one that is not stays LOST_WORK."""
    tmp = archive_features
    pipe = tmp / "pipe"
    reg = tmp / "projects.json"
    saved = os.environ.get("FEATUREFORGE_PROJECTS")
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    try:
        slug = store.create_feature("Thing", "x\nrepo: alpha", tmp / "features")
        ancestor_task = "adhoc-sha-ancestor-1796000000004"
        no_task = "adhoc-sha-no-1796000000005"
        checklist_text = (f"- [ ] FF-1 Sha ancestor <!-- task: {ancestor_task} deps: -->\n"
                          f"- [ ] FF-2 Sha not ancestor <!-- task: {no_task} deps: -->\n")
        store.write_file(slug, "checklist.md", checklist_text, tmp / "features")
        r = status.sync(slug, tmp / "features")
        assert "FF-1" in r["ticked"], f"FF-1 should tick, states: {r['states'].get('FF-1')}"
        assert r["states"]["FF-1"]["rule"] == "sha"
        assert "FF-2" not in r["ticked"], f"FF-2 should not tick, states: {r['states'].get('FF-2')}"
        assert r["states"]["FF-2"]["state"] == status.LOST_WORK
    finally:
        if saved:
            os.environ["FEATUREFORGE_PROJECTS"] = saved
        else:
            os.environ.pop("FEATUREFORGE_PROJECTS", None)


def test_a_shared_name_start_alone_never_ticks_an_item(archive_features):
    """The reason names an id that matches no task; merged tasks that only start with the same word are no proof, so both items stay open as lost work."""
    tmp = archive_features
    pipe = tmp / "pipe"
    reg = tmp / "projects.json"
    saved = os.environ.get("FEATUREFORGE_PROJECTS")
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    try:
        slug = store.create_feature("Thing", "x\nrepo: alpha", tmp / "features")
        one_task = "adhoc-prefix-one-1796000000006"
        two_task = "adhoc-prefix-two-1796000000008"
        checklist_text = (f"- [ ] FF-1 Prefix one match <!-- task: {one_task} deps: -->\n"
                          f"- [ ] FF-2 Prefix two matches <!-- task: {two_task} deps: -->\n")
        store.write_file(slug, "checklist.md", checklist_text, tmp / "features")
        r = status.sync(slug, tmp / "features")
        for item in ("FF-1", "FF-2"):
            assert item not in r["ticked"], f"{item} should not tick, states: {r['states'].get(item)}"
            assert r["states"][item]["state"] == status.LOST_WORK
    finally:
        if saved:
            os.environ["FEATUREFORGE_PROJECTS"] = saved
        else:
            os.environ.pop("FEATUREFORGE_PROJECTS", None)


def test_unexplained_reason_stays_lost_work(archive_features):
    """An unexplained reason stays LOST_WORK."""
    tmp = archive_features
    pipe = tmp / "pipe"
    reg = tmp / "projects.json"
    saved = os.environ.get("FEATUREFORGE_PROJECTS")
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    try:
        slug = store.create_feature("Thing", "x\nrepo: alpha", tmp / "features")
        unex_task = "adhoc-unex-1796000000011"
        checklist_text = f"- [ ] FF-1 Unexplained <!-- task: {unex_task} deps: -->\n"
        store.write_file(slug, "checklist.md", checklist_text, tmp / "features")
        r = status.sync(slug, tmp / "features")
        assert "FF-1" not in r["ticked"], f"FF-1 should not tick, states: {r['states'].get('FF-1')}"
        assert r["states"]["FF-1"]["state"] == status.LOST_WORK
    finally:
        if saved:
            os.environ["FEATUREFORGE_PROJECTS"] = saved
        else:
            os.environ.pop("FEATUREFORGE_PROJECTS", None)


def test_sweep_dry_run_summary_has_per_rule_counts(archive_features):
    """A dry-run sweep over a temp features dir with one item per rule asserts ticks, labels and per-rule summary."""
    tmp = archive_features
    pipe = tmp / "pipe"
    reg = tmp / "projects.json"
    saved = os.environ.get("FEATUREFORGE_PROJECTS")
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    try:
        feat_root = tmp / "features"
        slug = store.create_feature("Thing", "x\nrepo: alpha", feat_root)
        # One item per rule
        owner_task = "adhoc-owner-drop-1796000000001"
        ancestor_task = "adhoc-sha-ancestor-1796000000004"
        one_prefix_task = "adhoc-prefix-one-1796000000006"
        unex_task = "adhoc-unex-1796000000011"
        checklist_text = (f"- [ ] FF-1 Owner <!-- task: {owner_task} deps: -->\n"
                          f"- [ ] FF-2 Sha <!-- task: {ancestor_task} deps: -->\n"
                          f"- [ ] FF-3 Prefix <!-- task: {one_prefix_task} deps: -->\n"
                          f"- [ ] FF-4 Unex <!-- task: {unex_task} deps: -->\n")
        store.write_file(slug, "checklist.md", checklist_text, feat_root)
        result = checkoff.sweep(feat_root, dry_run=True)
        # Check per-rule summary
        assert "rule_summary" in result
        assert "owner" in result["rule_summary"], f"expected owner in rule_summary, got: {result['rule_summary'].keys()}"
        assert "sha" in result["rule_summary"], f"expected sha in rule_summary"
        assert "prefix" not in result["rule_summary"], "a shared name start alone must not count as a rule"
        assert result["rule_summary"]["owner"]["count"] == 1
        assert result["rule_summary"]["sha"]["count"] == 1
        # Check ticks
        ticked_items = {row["item"] for row in result["ticked"]}
        assert "FF-1" in ticked_items, f"FF-1 should be ticked, ticked: {ticked_items}"
        assert "FF-2" in ticked_items, f"FF-2 should be ticked"
        assert "FF-3" not in ticked_items, f"FF-3 should not be ticked"
        assert "FF-4" not in ticked_items, f"FF-4 should not be ticked"
        # Check rule field on ticked items
        ticked_by_item = {row["item"]: row for row in result["ticked"]}
        assert ticked_by_item["FF-1"].get("rule") == "owner"
        assert ticked_by_item["FF-2"].get("rule") == "sha"
        # Check undecided includes FF-3 and FF-4
        undecided_items = {row["item"] for row in result["undecided"]}
        assert {"FF-3", "FF-4"} <= undecided_items, f"FF-3 and FF-4 should be undecided, undecided: {undecided_items}"
    finally:
        if saved:
            os.environ["FEATUREFORGE_PROJECTS"] = saved
        else:
            os.environ.pop("FEATUREFORGE_PROJECTS", None)
