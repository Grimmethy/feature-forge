"""Tests for server/core/refile.py: one-click refile of lost work (lost-work feature FF-1/1c). Plain unittest, standard library only.
The Agent Manager queue script is replaced by a recorder, so nothing is ever queued for real."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist, filing, refile, store

CHECKLIST = """# Checklist: Thing

- [ ] FF-1 Lost hub <!-- task: hub-parent filed: 2026-11-25T10:00:00Z deps: -->
- [ ] FF-2 Lost single task <!-- task: t-lost filed: 2026-11-25T10:00:00Z deps: -->
  Build the thing in alpha.
- [ ] FF-3 Still building <!-- task: t-review filed: 2026-11-25T10:00:00Z deps: -->
- [ ] FF-4 Not filed <!-- deps: -->
- [ ] FF-5 Item with pieces <!-- deps: -->
  - [ ] 5a First piece <!-- task: t-piece-lost filed: 2026-11-25T10:00:00Z -->
    Piece text for 5a.
  - [ ] 5b Second piece <!-- task: t-piece-ok filed: 2026-11-25T10:00:00Z -->
- [x] FF-6 Done <!-- task: t-done merged: 2026-11-25T11:00:00Z -->
"""

ARCHIVED = {"terminalDisposition": "abandoned", "manualArchive": {"reason": "retired: wrong premise", "at": "2026-11-26T00:00:00Z", "actor": "operator"}}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.pipe = self.tmp / "pipe"
        for s in ("done", "review", "adhoc", "done/_archived_no_action"):
            (self.pipe / "queue" / s).mkdir(parents=True)
        # a retired hub: 2 pieces, the first merged, the second and third never built
        self.put("done/_archived_no_action", "hub-parent", dict(ARCHIVED, subTasks=[{"id": "H-01"}, {"id": "H-02"}, {"id": "H-03"}]))
        self.put("done", "H-01", {"status": "done", "mergedAt": "2026-11-25T12:00:00Z", "title": "piece one", "promptContext": {"rawText": "one"}})
        self.put("done/_archived_no_action", "H-02", dict(ARCHIVED, title="piece two", promptContext={"rawText": "text of piece two"}))
        self.put("adhoc", "H-03", {"title": "piece three", "promptContext": {"rawText": "text of piece three"}})
        self.put("done/_archived_no_action", "t-lost", dict(ARCHIVED, title="lost single"))
        self.put("review", "t-review", {"status": "review"})
        self.put("done/_archived_no_action", "t-piece-lost", dict(ARCHIVED, title="lost piece"))
        self.put("review", "t-piece-ok", {"status": "review"})
        self.put("done", "t-done", {"status": "done", "mergedAt": "2026-11-25T11:00:00Z"})
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]))
        saved = os.environ.get("FEATUREFORGE_PROJECTS")
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        self.addCleanup(lambda: os.environ.__setitem__("FEATUREFORGE_PROJECTS", saved) if saved else os.environ.pop("FEATUREFORGE_PROJECTS", None))
        self.slug = store.create_feature("Thing", "x\nrepo: alpha", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)
        self.queued = []
        real = filing._queue_task

        def fake(project, title, text, raised_from, dep_tasks, feature_slug=None):
            self.queued.append({"title": title, "text": text, "raised": raised_from, "deps": list(dep_tasks), "slug": feature_slug, "label": project["label"]})
            return f"new-{len(self.queued)}"
        filing._queue_task = fake
        self.addCleanup(lambda: setattr(filing, "_queue_task", real))

    def put(self, state, tid, rec):
        (self.pipe / "queue" / state / f"{tid}.json").write_text(json.dumps(rec))

    def items(self):
        return {i["id"]: i for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))}


class RefileTests(Base):
    def test_a_lost_hub_refiles_only_its_unbuilt_pieces_as_a_chain_with_their_own_text(self):
        r = refile.refile_lost(self.slug, "FF-1", self.root)
        self.assertEqual(r["tasksCreated"], ["new-1", "new-2"])
        self.assertEqual([q["title"] for q in self.queued], ["Refile: piece two", "Refile: piece three"])
        self.assertIn("text of piece two", self.queued[0]["text"])
        self.assertIn("text of piece three", self.queued[1]["text"])
        self.assertEqual([q["deps"] for q in self.queued], [[], ["new-1"]])
        self.assertTrue(all(q["slug"] == self.slug for q in self.queued))
        self.assertIn("hub-parent", self.queued[0]["text"])

    def test_the_line_points_at_the_last_new_task_and_remembers_the_old_one(self):
        refile.refile_lost(self.slug, "FF-1", self.root)
        m = self.items()["FF-1"]["meta"]
        self.assertEqual((m["task"], m["refiled"], m["refiled-from"]), ("new-2", "new-1,new-2", "hub-parent"))

    def test_a_lost_single_task_is_refiled_once_with_the_items_text(self):
        r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["tasksCreated"], ["new-1"])
        self.assertIn("Build the thing in alpha.", self.queued[0]["text"])
        self.assertEqual(self.items()["FF-2"]["meta"]["task"], "new-1")

    def test_work_that_is_not_lost_is_refused(self):
        with self.assertRaises(filing.FilingError):
            refile.refile_lost(self.slug, "FF-3", self.root)
        self.assertEqual(self.queued, [])

    def test_an_unfiled_item_and_a_done_item_are_refused(self):
        for item in ("FF-4", "FF-6"):
            with self.assertRaises(filing.FilingError):
                refile.refile_lost(self.slug, item, self.root)
        self.assertEqual(self.queued, [])

    def test_the_same_lost_task_is_never_refiled_twice(self):
        refile.refile_lost(self.slug, "FF-2", self.root)
        # the line now points at new-1; put the old id back to try a second refile of the same lost task
        text = store.read_file(self.slug, "checklist.md", self.root).replace("task: new-1", "task: t-lost")
        store.write_file(self.slug, "checklist.md", text, self.root)
        with self.assertRaises(filing.FilingError):
            refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(len(self.queued), 1)

    def test_one_lost_piece_is_refiled_and_only_that_piece_line_changes(self):
        r = refile.refile_lost(self.slug, "FF-5", self.root, "5a")
        self.assertEqual(r["tasksCreated"], ["new-1"])
        ps = {p["id"]: p for p in checklist.pieces(self.items()["FF-5"])}
        self.assertEqual((ps["5a"]["meta"]["task"], ps["5a"]["meta"]["refiled-from"]), ("new-1", "t-piece-lost"))
        self.assertEqual(ps["5b"]["meta"]["task"], "t-piece-ok")

    def test_a_piece_that_is_still_building_is_refused(self):
        with self.assertRaises(filing.FilingError):
            refile.refile_lost(self.slug, "FF-5", self.root, "5b")

    def test_a_hub_piece_whose_record_is_gone_is_refused_before_anything_is_queued(self):
        (self.pipe / "queue" / "adhoc" / "H-03.json").unlink()
        with self.assertRaises(filing.FilingError):
            refile.refile_lost(self.slug, "FF-1", self.root)
        self.assertEqual(self.queued, [])


class RefileRepoTests(Base):
    """A lost task that was filed into the wrong pipeline is filed again into the repo its text names (2026-12-21)."""

    def setUp(self):
        super().setUp()
        reg = Path(os.environ["FEATUREFORGE_PROJECTS"])
        reg.write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"},
            {"repoRoot": "/r/beta", "pipelineDir": str(self.tmp / "beta-pipe"), "domainsPath": "y", "label": "beta"},
        ]))

    def rewrite(self, old, new):
        text = store.read_file(self.slug, "checklist.md", self.root)
        self.assertIn(old, text)
        store.write_file(self.slug, "checklist.md", text.replace(old, new), self.root)

    def test_an_item_goes_to_the_repo_its_sentence_names(self):
        self.rewrite("Build the thing in alpha.", "Build the thing. Repo: beta.")
        refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual([q["label"] for q in self.queued], ["beta"])
        self.assertIn("Repo: beta.", self.queued[0]["text"])
        self.assertEqual(self.items()["FF-2"]["meta"]["pipeline"], "beta")

    def test_a_piece_goes_to_the_repo_its_line_names_and_records_it(self):
        self.rewrite("Piece text for 5a.", "Piece text for 5a.\n    Repo: beta")
        refile.refile_lost(self.slug, "FF-5", self.root, "5a")
        self.assertEqual([q["label"] for q in self.queued], ["beta"])
        self.assertEqual(checklist.pieces(self.items()["FF-5"])[0]["meta"]["repo"], "beta")

    def test_hub_pieces_go_to_the_named_repo_with_their_text_read_from_the_old_one(self):
        self.rewrite("deps: -->\n- [ ] FF-2", "deps: -->\n  Repo: beta.\n- [ ] FF-2")
        refile.refile_lost(self.slug, "FF-1", self.root)
        self.assertEqual([q["label"] for q in self.queued], ["beta", "beta"])
        self.assertIn("text of piece two", self.queued[0]["text"])

    def test_an_unknown_name_is_refused_and_nothing_is_queued(self):
        self.rewrite("Build the thing in alpha.", "Repo: ghost.")
        with self.assertRaisesRegex(filing.FilingError, "ghost is not a registered"):
            refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(self.queued, [])


class RefileWaitsAndPremiumTests(Base):
    """The first new task waits for what a normal File waits for, and a premium item's new tasks are marked premium."""

    def rewrite(self, old, new):
        text = store.read_file(self.slug, "checklist.md", self.root)
        self.assertIn(old, text)
        store.write_file(self.slug, "checklist.md", text.replace(old, new), self.root)

    def test_a_lost_item_that_waits_for_another_waits_for_that_tasks_id(self):
        self.rewrite("task: t-lost filed: 2026-11-25T10:00:00Z deps: -->", "task: t-lost filed: 2026-11-25T10:00:00Z deps: FF-1 -->")
        refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(self.queued[0]["deps"], [self.items()["FF-1"]["meta"]["task"]])

    def test_a_premium_item_is_refiled_and_its_new_task_is_marked_premium(self):
        self.rewrite("task: t-lost filed:", "task: t-lost premium: true filed:")
        marked = []
        with mock.patch.object(filing, "_post", lambda path, body: marked.append((path, body)) or {}):
            r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["tasksCreated"], ["new-1"])
        self.assertEqual(marked, [("/api/task-anywhere/new-1/premium-priority?project=/r/alpha", {"enabled": True, "by": "operator-ui"})])
        self.assertNotIn("message", r)

    def test_a_premium_mark_that_cannot_be_applied_is_named_in_the_result(self):
        self.rewrite("task: t-lost filed:", "task: t-lost premium: true filed:")
        def refuse(path, body):
            raise filing.FilingError("Agent Manager is down")
        with mock.patch.object(filing, "_post", refuse):
            r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["tasksCreated"], ["new-1"])
        self.assertIn("FF-2", r["message"])
        self.assertIn("premium", r["message"])

    def test_a_wait_that_cannot_be_applied_is_named_in_the_result(self):
        self.rewrite("task: t-lost filed: 2026-11-25T10:00:00Z deps: -->", "task: t-lost filed: 2026-11-25T10:00:00Z deps: FF-1 -->")
        def refuse(project, title, text, raised_from, dep_tasks, feature_slug=None):
            raise filing.FilingError("the queue refused the wait")
        with mock.patch.object(filing, "_queue_task", refuse):
            r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["tasksCreated"], [])
        self.assertIn("FF-2", r["message"])
        self.assertIn("wait", r["message"])


class RefileFollowerTests(Base):
    """Followers waiting on a refiled task are pointed at the new last task; waits on live tasks are left alone."""

    def setUp(self):
        super().setUp()
        (self.pipe / "queue" / "blocked").mkdir(exist_ok=True)

    def read(self, state, tid):
        return json.loads((self.pipe / "queue" / state / f"{tid}.json").read_text())

    def test_a_follower_waiting_on_the_lost_task_is_redirected_to_the_new_last_task(self):
        self.put("adhoc", "f-adhoc", {"title": "follower", "dependsOn": ["t-lost"], "history": []})
        r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["tasksCreated"], ["new-1"])
        rec = self.read("adhoc", "f-adhoc")
        self.assertEqual(rec["dependsOn"], ["new-1"])
        ev = rec["history"][-1]
        self.assertEqual(ev["stage"], "redirect")
        self.assertEqual(ev["detail"]["old"], "t-lost")
        self.assertEqual(ev["detail"]["new"], "new-1")
        self.assertEqual(ev["detail"]["item"], "FF-2")
        self.assertTrue(ev["at"])
        self.assertEqual(r["redirected"], [{"id": "f-adhoc", "old": "t-lost", "new": "new-1"}])

    def test_a_follower_waiting_on_a_live_task_keeps_its_wait_unchanged(self):
        self.put("review", "f-live", {"title": "follower", "dependsOn": ["t-review"], "history": []})
        path = self.pipe / "queue" / "review" / "f-live.json"
        before = path.read_bytes()
        r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(r["redirected"], [])

    def test_a_mixed_wait_keeps_the_live_entry_and_its_order(self):
        self.put("blocked", "f-mixed", {"dependsOn": ["t-review", "t-lost"], "history": []})
        refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(self.read("blocked", "f-mixed")["dependsOn"], ["t-review", "new-1"])

    def test_a_follower_that_cannot_be_written_is_named_and_the_others_still_move(self):
        self.put("adhoc", "f-a", {"dependsOn": ["t-lost"], "history": []})
        self.put("adhoc", "f-b", {"dependsOn": ["t-lost"], "history": []})
        real = refile._write_record

        def refuse_a(path, rec):
            if path.stem == "f-a":
                raise OSError("disk full")
            real(path, rec)
        with mock.patch.object(refile, "_write_record", refuse_a):
            r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertIn("f-a still waiting on archived t-lost", r["message"])
        self.assertEqual([m["id"] for m in r["redirected"]], ["f-b"])
        self.assertEqual(self.read("adhoc", "f-b")["dependsOn"], ["new-1"])
        self.assertEqual(self.read("adhoc", "f-a")["dependsOn"], ["t-lost"])


class RefileBranchTests(Base):
    """Each test pins one branch of refile.py that the other tests walk past without noticing which way it went."""

    def test_replaced_ids_has_no_blank_and_no_repeated_entries(self):
        self.assertEqual(refile._replaced_ids({"meta": {"task": "t-lost", "refiled-from": "t-lost,t-old"}}), ["t-lost", "t-old"])
        self.assertEqual(refile._replaced_ids({"meta": {"task": "", "refiled-from": ""}}), [])

    def test_a_follower_in_a_drafting_lane_folder_is_redirected(self):
        lane = self.pipe / "queue" / "drafting" / "lane-1"
        lane.mkdir(parents=True)
        (lane / "f-lane.json").write_text(json.dumps({"dependsOn": ["t-lost"], "history": []}))
        r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["redirected"], [{"id": "f-lane", "old": "t-lost", "new": "new-1"}])

    def test_a_follower_that_waits_twice_on_the_lost_task_ends_with_the_new_task_once(self):
        self.put("adhoc", "f-twice", {"dependsOn": ["t-lost", "t-lost"], "history": []})
        refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(json.loads((self.pipe / "queue" / "adhoc" / "f-twice.json").read_text())["dependsOn"], ["new-1"])

    def test_a_pipeline_shared_by_two_projects_is_read_once(self):
        reg = Path(os.environ["FEATUREFORGE_PROJECTS"])
        reg.write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"},
            {"repoRoot": "/r/alpha-2", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha-2"},
        ]))
        self.put("adhoc", "f-a", {"dependsOn": ["t-lost"], "history": []})
        real = refile._write_record

        def refuse_a(path, rec):
            if path.stem == "f-a":
                raise OSError("disk full")
            real(path, rec)
        with mock.patch.object(refile, "_write_record", refuse_a):
            r = refile.refile_lost(self.slug, "FF-2", self.root)
        self.assertEqual(r["message"].count("f-a still waiting"), 1)


if __name__ == "__main__":
    unittest.main()
