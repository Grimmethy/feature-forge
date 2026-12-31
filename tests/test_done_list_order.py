"""The Done chip lists completed features newest completion first with a completion date. The date is stored when a feature turns Done
(order_sync.reconcile) and read back by store.list_features; a feature that was already Done falls back to its last update time.
No network: rank_push.push is replaced by a recorder and the filing HTTP call is made to refuse."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, order_sync, rank_push, store
try:
    from server import app as appmod
except ImportError:
    appmod = None

OPEN = "# Checklist: X\n\n- [ ] FF-1 Only item <!-- task: adhoc-x-1796000000001 deps: -->\n"
DONE = "# Checklist: X\n\n- [x] FF-1 Only item <!-- task: adhoc-x-1796000000001 merged: 2026-12-01T01:00:00Z deps: -->\n"


def _refuse(*a, **k):
    raise AssertionError("a test reached the network")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        for t in ("Alpha", "Bravo", "Charlie", "Delta"):
            store.create_feature(t, "x", self.root)
        store.write_order(self.root, ["alpha", "bravo", "charlie", "delta"])
        for p in (mock.patch.object(rank_push, "push", lambda root=None, now=None: {"synced": True}), mock.patch.object(filing, "_urlopen", _refuse)):
            p.start()
            self.addCleanup(p.stop)

    def checklist(self, slug, text, mtime=None):
        store.write_file(slug, "checklist.md", text, self.root)
        if mtime is not None:
            for f in (self.root / slug).glob("*.md"):
                os.utime(f, (mtime, mtime))

    def turn_done(self, slug):
        before = order_sync.snapshot(self.root)
        self.checklist(slug, DONE)
        order_sync.reconcile(self.root, before)

    def row(self, slug):
        return next(r for r in store.list_features(self.root) if r["slug"] == slug)


class CompletionTimeTests(Base):
    def test_the_time_is_stored_when_a_feature_turns_done_and_read_back(self):
        with mock.patch.object(store.time, "time", return_value=1800000000.0):
            self.turn_done("bravo")
        self.assertEqual(store.completed_at(self.root, "bravo"), 1800000000.0)
        self.assertEqual(self.row("bravo")["completed"], 1800000000.0)
        self.assertEqual(self.row("bravo")["status"], "Done")

    def test_a_feature_that_is_not_done_has_no_completed_field_and_nothing_is_stored(self):
        self.assertNotIn("completed", self.row("alpha"))
        self.assertIsNone(store.completed_at(self.root, "alpha"))

    def test_an_already_done_feature_falls_back_to_its_last_update_time_and_nothing_is_written(self):
        self.checklist("alpha", DONE, mtime=1700000000)
        before = order_sync.snapshot(self.root)
        order_sync.reconcile(self.root, before)          # Done before and after: not a transition
        self.assertIsNone(store.completed_at(self.root, "alpha"))
        self.assertEqual(self.row("alpha")["completed"], self.row("alpha")["updated"])
        self.assertFalse((self.root / "alpha" / store.COMPLETED_FILE).exists())

    def test_a_stored_time_wins_over_the_update_time_and_the_dotfile_does_not_move_updated(self):
        self.checklist("alpha", DONE, mtime=1700000000)
        updated = self.row("alpha")["updated"]
        store.record_completed(self.root, "alpha", 1750000000.0)
        row = self.row("alpha")
        self.assertEqual((row["completed"], row["updated"]), (1750000000.0, updated))
        self.assertEqual([p.name for p in (self.root / "alpha").glob(".completed-*.tmp")], [], "no temp file left behind")

    def test_reopening_forgets_the_time_and_the_next_completion_is_stamped_afresh(self):
        with mock.patch.object(store.time, "time", return_value=1800000000.0):
            self.turn_done("bravo")
        before = order_sync.snapshot(self.root)
        self.checklist("bravo", DONE + "- [ ] FF-2 New work <!-- deps: -->\n")
        order_sync.reconcile(self.root, before)
        self.assertIsNone(store.completed_at(self.root, "bravo"))
        self.assertNotIn("completed", self.row("bravo"))
        with mock.patch.object(store.time, "time", return_value=1800000500.0):
            before = order_sync.snapshot(self.root)
            self.checklist("bravo", DONE + "- [x] FF-2 New work <!-- deps: -->\n")
            order_sync.reconcile(self.root, before)
        self.assertEqual(store.completed_at(self.root, "bravo"), 1800000500.0)

    def test_a_corrupt_stored_time_falls_back_to_the_update_time(self):
        self.checklist("alpha", DONE)
        (self.root / "alpha" / store.COMPLETED_FILE).write_text("not a number")
        self.assertIsNone(store.completed_at(self.root, "alpha"))
        self.assertEqual(self.row("alpha")["completed"], self.row("alpha")["updated"])


class DoneListTests(Base):
    def setUp(self):
        super().setUp()
        self.checklist("alpha", DONE, mtime=1700000000)                  # fallback time, oldest
        self.checklist("bravo", DONE, mtime=1700000500)
        store.record_completed(self.root, "bravo", 1790000000.0)         # stored, newest
        self.checklist("charlie", DONE, mtime=1750000000)                # fallback time, middle

    def test_done_features_are_newest_completion_first_and_only_done_ones(self):
        self.assertEqual([r["slug"] for r in store.done_features(self.root)], ["bravo", "charlie", "alpha"])

    def test_the_done_list_does_not_depend_on_the_priority_order(self):
        store.write_order(self.root, ["alpha", "charlie", "bravo", "delta"])
        self.assertEqual([r["slug"] for r in store.done_features(self.root)], ["bravo", "charlie", "alpha"])

    def test_no_rank_is_given_to_any_done_card(self):
        self.assertEqual(store.feature_ranks(self.root), {"delta": 1})
        self.assertEqual(store.placed_ranks(self.root), {"delta": 1})

    @unittest.skipIf(appmod is None, "flask and markdown are not installed")
    def test_the_route_answers_the_sorted_done_rows_with_their_completion_time_and_the_plain_list_is_unchanged(self):
        c = appmod.create_app(self.root).test_client()
        rows = c.get("/api/features?status=Done").get_json()
        self.assertEqual([(r["slug"], r["status"]) for r in rows], [("bravo", "Done"), ("charlie", "Done"), ("alpha", "Done")])
        self.assertEqual(rows[0]["completed"], 1790000000.0)
        self.assertTrue(all(isinstance(r["completed"], float) for r in rows))
        self.assertEqual([r["slug"] for r in c.get("/api/features").get_json()], ["alpha", "bravo", "charlie", "delta"])

    @unittest.skipIf(appmod is None, "flask and markdown are not installed")
    def test_marking_the_last_item_done_through_the_app_stores_the_time(self):
        c = appmod.create_app(self.root).test_client()
        self.checklist("delta", OPEN)
        self.assertIsNone(store.completed_at(self.root, "delta"))
        r = c.post("/api/features/delta/checklist/FF-1/mark-done", json={"reason": "done by hand", "ref": "abc1234"})
        self.assertLess(r.status_code, 400, r.get_data(as_text=True))
        self.assertIsNotNone(store.completed_at(self.root, "delta"))
        self.assertEqual(store.done_features(self.root)[0]["slug"], "delta")


if __name__ == "__main__":
    unittest.main()
