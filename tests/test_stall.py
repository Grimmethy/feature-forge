"""Tests for server/core/stall.py (board stall colours, owner grill 2026-12-06) and the stall field of GET /api/features.
Each test builds a temp features folder and a temp pipeline queue; the projects registry is passed in (or pointed at by FEATUREFORGE_PROJECTS)."""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import stall, store  # noqa: E402

NOW = 1_800_000_000.0


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


class StallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "features"
        self.root.mkdir()
        self.pipe = base / "pipe"
        self.projects = [{"label": "demo", "repoRoot": str(base / "repo"), "pipelineDir": str(self.pipe)}]

    def tearDown(self):
        self.tmp.cleanup()

    def feature(self, slug, lines, prior=None):
        d = self.root / slug
        d.mkdir()
        (d / "request.md").write_text("# %s\n\nrepo: demo\n" % slug)
        (d / "checklist.md").write_text("# Checklist: %s\n\n%s\n" % (slug, "\n".join(lines)))
        if prior is not None:
            (d / "prior-art.md").write_text(prior)

    def record(self, state, tid, at, stage=None, lane=None, **extra):
        folder = self.pipe / "queue" / state / (lane or "") if state == "drafting" else self.pipe / "queue" / state
        folder.mkdir(parents=True, exist_ok=True)
        rec = {"id": tid, "history": [{"stage": stage or state, "at": iso(at)}]}
        rec.update(extra)
        (folder / ("%s.json" % tid)).write_text(json.dumps(rec))

    def stall_of(self, slug):
        rows = [r for r in store.list_features(self.root) if r["slug"] == slug]
        stall.annotate(rows, self.root, now=NOW, projects=self.projects)
        return rows[0]["stall"]

    def test_needs_clarification_piece_is_red_with_its_line_and_question(self):
        self.feature("f1", ["- [x] FF-1 Done one <!-- task: adhoc-a-1796000000001 -->",
                            "- [ ] FF-2 Asks <!-- task: adhoc-b-1796000000002 -->"])
        self.record("needs-clarification", "adhoc-b-1796000000002", NOW - 20 * 3600,
                    needsClarification={"reason": "design-decision", "openQuestions": "Which format?"})
        s = self.stall_of("f1")
        self.assertEqual(s["colour"], "red")
        self.assertEqual(s["line"], "FF-2 waits on a question · 20h")
        self.assertIn("Which format?", s["detail"])

    def test_blocked_piece_is_red(self):
        self.feature("f2", ["- [ ] FF-1 Blocked <!-- task: adhoc-c-1796000000003 -->"])
        self.record("blocked", "adhoc-c-1796000000003", NOW - 300, blockedReason="review said no")
        s = self.stall_of("f2")
        self.assertEqual((s["colour"], s["line"]), ("red", "FF-1 is blocked · 5m"))
        self.assertEqual(s["detail"], "review said no")

    def test_applied_branch_not_merged_is_red_and_a_merged_one_is_not(self):
        self.feature("f3", ["- [ ] FF-1 Applied <!-- task: adhoc-d-1796000000004 -->"])
        self.record("done", "adhoc-d-1796000000004", NOW - 17 * 3600, stage="applied", branch="agent/adhoc-d-1796000000004")
        self.assertEqual(self.stall_of("f3")["line"], "FF-1 applied, not merged · 17h")
        self.feature("f3b", ["- [ ] FF-1 Merged <!-- task: adhoc-e-1796000000005 -->"])
        self.record("done", "adhoc-e-1796000000005", NOW - 17 * 3600, stage="applied", branch="agent/x", mergedAt=iso(NOW - 3600))
        self.assertEqual(self.stall_of("f3b")["colour"], "yellow")

    def test_idle_two_hours_is_yellow_with_the_waiting_piece(self):
        self.feature("f4", ["- [ ] FF-1 Waiting <!-- task: adhoc-f-1796000000006 -->"])
        self.record("pending", "adhoc-f-1796000000006", NOW - 2 * 3600)
        s = self.stall_of("f4")
        self.assertEqual((s["colour"], s["line"]), ("yellow", "FF-1 waiting for a lane · 2h"))

    def test_changed_ten_minutes_ago_is_green(self):
        self.feature("f5", ["- [ ] FF-1 Moving <!-- task: adhoc-g-1796000000007 -->"])
        self.record("pending", "adhoc-g-1796000000007", NOW - 600)
        self.assertEqual(self.stall_of("f5")["colour"], "green")

    def test_a_piece_in_drafting_is_green_even_when_its_last_row_is_old(self):
        self.feature("f6", ["- [ ] FF-1 Drafting <!-- task: adhoc-h-1796000000008 -->"])
        self.record("drafting", "adhoc-h-1796000000008", NOW - 5 * 3600, lane="worker-3090")
        self.assertEqual(self.stall_of("f6")["colour"], "green")

    def test_done_feature_has_no_stall(self):
        self.feature("f7", ["- [x] FF-1 Done <!-- task: adhoc-i-1796000000009 -->"])
        self.assertIsNone(self.stall_of("f7"))

    def test_failed_search_with_nothing_started_is_red_and_not_once_a_piece_started(self):
        self.feature("f8", ["- [ ] FF-1 First <!-- task: adhoc-j-1796000000010 -->"], prior="searched: 2026-12-06 status: failed\n")
        self.record("adhoc", "adhoc-j-1796000000010", NOW - 600)
        s = self.stall_of("f8")
        self.assertEqual((s["colour"], s["line"]), ("red", "first piece held: prior-art search failed"))
        self.feature("f8b", ["- [ ] FF-1 First <!-- task: adhoc-k-1796000000011 -->"], prior="searched: 2026-12-06 status: failed\n")
        self.record("drafting", "adhoc-k-1796000000011", NOW - 600, lane="worker-cloud3")
        self.assertEqual(self.stall_of("f8b")["colour"], "green")

    def test_failed_search_does_not_hold_a_feature_whose_earlier_item_is_ticked(self):
        self.feature("f8c", ["- [x] FF-1 Merged first <!-- task: adhoc-s-1796000000020 -->",
                             "- [ ] FF-2 Next <!-- task: adhoc-t-1796000000021 -->"], prior="searched: 2026-12-06 status: failed\n")
        self.record("pending", "adhoc-t-1796000000021", NOW - 600)
        self.assertEqual(self.stall_of("f8c")["colour"], "green")

    def test_oldest_hard_stall_leads_and_the_rest_are_counted(self):
        self.feature("f9", ["- [ ] FF-1 New block <!-- task: adhoc-l-1796000000012 -->",
                            "- [ ] FF-2 Old question <!-- task: adhoc-m-1796000000013 -->"])
        self.record("blocked", "adhoc-l-1796000000012", NOW - 3600)
        self.record("needs-clarification", "adhoc-m-1796000000013", NOW - 3 * 86400)
        s = self.stall_of("f9")
        self.assertEqual((s["line"], s["more"]), ("FF-2 waits on a question · 3d", 1))

    def test_red_wins_over_recent_activity(self):
        self.feature("f10", ["- [ ] FF-1 Asks <!-- task: adhoc-n-1796000000014 -->",
                             "- [ ] FF-2 Busy <!-- task: adhoc-o-1796000000015 -->"])
        self.record("needs-clarification", "adhoc-n-1796000000014", NOW - 7200)
        self.record("drafting", "adhoc-o-1796000000015", NOW - 60, lane="worker-3090")
        self.assertEqual(self.stall_of("f10")["colour"], "red")

    def test_a_stuck_hub_piece_makes_its_item_red(self):
        self.feature("f11", ["- [ ] FF-1 Hub <!-- task: adhoc-hub-1796000000016 -->"])
        self.record("coordinating", "adhoc-hub-1796000000016", NOW - 600, hubLabel="HUB0042",
                    subTasks=[{"id": "HUB0042-01-first"}, {"id": "HUB0042-02-second"}])
        self.record("done", "HUB0042-01-first", NOW - 7200, stage="applied", branch="agent/decompose-x")
        self.record("blocked", "HUB0042-02-second", NOW - 7200)
        s = self.stall_of("f11")
        self.assertEqual((s["colour"], s["line"], s["more"]), ("red", "FF-1 HUB0042-02 is blocked · 2h", 0))

    def test_items_with_pieces_use_the_unticked_pieces(self):
        self.feature("f12", ["- [ ] FF-1 Parent <!-- -->", "  - [x] 1a Done <!-- task: adhoc-p-1796000000017 -->",
                             "  - [ ] 1b Asks <!-- task: adhoc-q-1796000000018 -->"])
        self.record("needs-clarification", "adhoc-q-1796000000018", NOW - 3600)
        self.assertEqual(self.stall_of("f12")["line"], "FF-1/1b waits on a question · 1h")

    def test_open_items_with_nothing_filed_are_yellow(self):
        self.feature("f13", ["- [ ] FF-1 Not filed yet"])
        s = self.stall_of("f13")
        self.assertEqual((s["colour"], s["line"]), ("yellow", "nothing filed yet"))

    def test_open_items_with_no_repo_say_no_repo_chosen(self):
        self.feature("f14", ["- [ ] FF-1 No repo yet"])
        idx = stall.build_index(self.projects)
        self.assertEqual(stall.feature_stall("f14", self.root, idx, NOW, repo="", open_items=1)["line"], "no repo chosen")
        self.assertEqual(stall.feature_stall("f14", self.root, idx, NOW, repo="", open_items=0)["line"], "nothing filed yet")

    def test_index_reads_each_pipeline_once_even_when_registered_twice(self):
        self.record("pending", "adhoc-r-1796000000019", NOW)
        twice = self.projects + [dict(self.projects[0], label="alias")]
        self.assertEqual(stall.build_index(twice)["adhoc-r-1796000000019"][0], "pending")

    def test_age_text(self):
        self.assertEqual([stall.age_text(s) for s in (59, 600, 3600, 47 * 3600, 3 * 86400)], ["0m", "10m", "1h", "47h", "3d"])


    # FF-2 (owner 2026-12-06): green cards say what merged last and how long ago.
    def test_last_merge_is_the_newest_merged_item_ticked_or_not(self):
        self.feature("m1", ["- [x] FF-1 First thing <!-- task: adhoc-m-1796000000101 -->",
                            "- [x] FF-2 Second thing <!-- task: adhoc-m-1796000000102 -->",
                            "- [ ] FF-3 Working <!-- task: adhoc-m-1796000000103 -->"])
        self.record("done", "adhoc-m-1796000000101", NOW - 9000, stage="done", mergedAt=iso(NOW - 9000))
        self.record("done", "adhoc-m-1796000000102", NOW - 7200, stage="done", mergedAt=iso(NOW - 7200))
        self.record("drafting", "adhoc-m-1796000000103", NOW - 60, lane="worker-x")
        s = self.stall_of("m1")
        self.assertEqual(s["colour"], "green")
        self.assertEqual(s["lastMerge"]["label"], "FF-2")
        self.assertEqual(s["lastMerge"]["title"], "Second thing")
        self.assertEqual(s["lastMerge"]["at"], NOW - 7200)

    def test_last_merge_counts_pieces_and_ignores_unmerged_done_records(self):
        self.feature("m2", ["- [ ] FF-1 Hubbed <!-- task: adhoc-m-1796000000201 -->",
                            "  - [x] 1a Piece one <!-- task: adhoc-m-1796000000202 -->",
                            "- [ ] FF-2 Applied only <!-- task: adhoc-m-1796000000203 -->"])
        self.record("done", "adhoc-m-1796000000202", NOW - 100, stage="done", mergedAt=iso(NOW - 3000))
        self.record("done", "adhoc-m-1796000000203", NOW - 50, stage="applied", branch="agent/x")
        self.assertEqual(self.stall_of("m2")["colour"], "red")          # the applied-not-merged piece is a hard stall
        self.assertIsNone(self.stall_of("m2")["lastMerge"])             # only a green card carries the last merge
        m = stall.last_merge("m2", self.root, stall.build_index(self.projects))
        self.assertEqual(m["label"], "FF-1/1a")
        self.assertEqual(m["at"], NOW - 3000)

    def test_a_requeued_record_with_an_old_merged_at_is_not_a_merge(self):
        self.feature("m4", ["- [ ] FF-1 Requeued <!-- task: adhoc-m-1796000000401 -->"])
        self.record("pending", "adhoc-m-1796000000401", NOW - 60, mergedAt=iso(NOW - 500))
        self.assertIsNone(stall.last_merge("m4", self.root, stall.build_index(self.projects)))

    def test_no_merge_gives_none(self):
        self.feature("m3", ["- [ ] FF-1 Fresh <!-- task: adhoc-m-1796000000301 -->"])
        self.record("drafting", "adhoc-m-1796000000301", NOW - 60, lane="worker-x")
        s = self.stall_of("m3")
        self.assertEqual(s["colour"], "green")
        self.assertIsNone(s["lastMerge"])

class FeaturesRouteTest(unittest.TestCase):
    def test_get_features_carries_a_stall_field(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        reg = base / "projects.json"
        reg.write_text(json.dumps([{"label": "demo", "repoRoot": str(base / "r"), "pipelineDir": str(base / "p")}]))
        old = {k: os.environ.get(k) for k in ("FEATUREFORGE_PROJECTS", "FEATUREFORGE_FEATURES")}
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])
        from server import app as appmod
        froot = base / "features"
        (froot / "g1").mkdir(parents=True)
        (froot / "g1" / "request.md").write_text("# g1\n")
        (froot / "g1" / "checklist.md").write_text("# Checklist\n\n- [ ] FF-1 Open\n")
        application = appmod.create_app(froot) if hasattr(appmod, "create_app") else None
        if application is None:
            self.skipTest("server.app has no create_app(root)")
        rows = application.test_client().get("/api/features").get_json()
        self.assertEqual(rows[0]["stall"]["colour"], "yellow")


if __name__ == "__main__":
    unittest.main()
