"""A Done feature leaves features/order.json and shows no rank; new work puts it back at the bottom; the one-time cleanup removes only Done slugs.
No network: rank_push.push is replaced by a recorder in every test that can reach it, and rank_push's own HTTP call is made to refuse."""
import io
import json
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
        self.pushes = []
        p = mock.patch.object(rank_push, "push", lambda root=None, now=None: self.pushes.append(store.placed_ranks(root)) or {"synced": True})
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(filing, "_urlopen", _refuse)
        q.start()
        self.addCleanup(q.stop)

    def checklist(self, slug, text):
        store.write_file(slug, "checklist.md", text, self.root)

    def order(self):
        return store.read_order(self.root)


class StoreHelperTests(Base):
    def test_remove_from_order_takes_one_slug_out_keeps_the_rest_in_order_and_is_a_no_op_when_absent(self):
        self.assertTrue(store.remove_from_order(self.root, "bravo"))
        self.assertEqual(self.order(), ["alpha", "charlie", "delta"])
        before = (self.root / "order.json").stat().st_mtime_ns
        self.assertFalse(store.remove_from_order(self.root, "bravo"))
        self.assertFalse(store.remove_from_order(self.root, "ghost"))
        self.assertEqual((self.order(), (self.root / "order.json").stat().st_mtime_ns), (["alpha", "charlie", "delta"], before), "nothing was written")

    def test_remove_is_atomic_no_temp_file_is_left_behind(self):
        store.remove_from_order(self.root, "alpha")
        self.assertEqual([p.name for p in self.root.glob(".order-*")], [])

    def test_append_to_order_goes_to_the_bottom_never_twice_and_only_when_an_order_exists(self):
        store.remove_from_order(self.root, "bravo")
        self.assertTrue(store.append_to_order(self.root, "bravo"))
        self.assertEqual(self.order(), ["alpha", "charlie", "delta", "bravo"])
        self.assertFalse(store.append_to_order(self.root, "bravo"))
        self.assertEqual(self.order(), ["alpha", "charlie", "delta", "bravo"])
        (self.root / "order.json").unlink()
        self.assertFalse(store.append_to_order(self.root, "alpha"))
        self.assertFalse((self.root / "order.json").exists(), "no order saved: none is invented")

    def test_feature_ranks_gives_no_rank_to_done_and_numbers_the_rest_from_one(self):
        self.checklist("alpha", DONE)
        self.assertEqual(store.feature_ranks(self.root), {"bravo": 1, "charlie": 2, "delta": 3})
        self.assertEqual(store.placed_ranks(self.root), {"bravo": 1, "charlie": 2, "delta": 3})


class ReconcileTests(Base):
    def test_a_feature_that_turns_done_leaves_the_order_the_rest_move_up_and_ranks_are_pushed_once(self):
        before = order_sync.snapshot(self.root)
        self.checklist("bravo", DONE)
        res = order_sync.reconcile(self.root, before)
        self.assertEqual((res["removed"], res["added"], res["pushed"]), (["bravo"], [], True))
        self.assertEqual(self.order(), ["alpha", "charlie", "delta"])
        self.assertEqual(self.pushes, [{"alpha": 1, "charlie": 2, "delta": 3}])

    def test_nothing_changed_means_no_write_and_no_push(self):
        before = order_sync.snapshot(self.root)
        self.assertEqual(order_sync.reconcile(self.root, before), {"removed": [], "added": [], "pushed": False})
        self.assertEqual(self.pushes, [])

    def test_a_done_feature_that_gets_new_work_comes_back_at_the_bottom(self):
        self.checklist("alpha", DONE)
        order_sync.reconcile(self.root, order_sync.snapshot(self.root, "alpha") | {"alpha": "Building"})
        self.assertEqual(self.order(), ["bravo", "charlie", "delta"])
        before = order_sync.snapshot(self.root)
        self.assertEqual(before["alpha"], "Done")
        self.checklist("alpha", DONE + "- [ ] FF-2 New work <!-- deps: -->\n")
        res = order_sync.reconcile(self.root, before)
        self.assertEqual((res["added"], res["pushed"]), (["alpha"], True))
        self.assertEqual(self.order(), ["bravo", "charlie", "delta", "alpha"])
        self.assertEqual(self.pushes[-1], {"bravo": 1, "charlie": 2, "delta": 3, "alpha": 4})

    def test_a_feature_that_was_not_done_and_is_not_in_the_order_is_not_added(self):
        store.remove_from_order(self.root, "delta")
        before = order_sync.snapshot(self.root)
        self.checklist("delta", OPEN)
        self.assertEqual(order_sync.reconcile(self.root, before)["added"], [])
        self.assertNotIn("delta", self.order())


class CleanupTests(Base):
    def setUp(self):
        super().setUp()
        self.checklist("alpha", DONE)
        self.checklist("charlie", DONE)
        store.write_order(self.root, ["alpha", "bravo", "charlie", "delta", "not-a-feature"])

    def test_dry_run_lists_the_done_slugs_and_changes_and_pushes_nothing(self):
        res = order_sync.cleanup(self.root, dry_run=True)
        self.assertEqual((res["removed"], res["pushed"], res["dry_run"]), (["alpha", "charlie"], False, True))
        self.assertEqual(self.order(), ["alpha", "bravo", "charlie", "delta", "not-a-feature"])
        self.assertEqual(self.pushes, [])

    def test_apply_removes_only_done_slugs_closes_the_gaps_and_pushes_once(self):
        res = order_sync.cleanup(self.root, dry_run=False)
        self.assertEqual((res["removed"], res["kept"], res["pushed"]), (["alpha", "charlie"], 3, True))
        self.assertEqual(self.order(), ["bravo", "delta", "not-a-feature"], "non-Done and unknown slugs stay")
        self.assertEqual(self.pushes, [{"bravo": 1, "delta": 2}])
        again = order_sync.cleanup(self.root, dry_run=False)
        self.assertEqual((again["removed"], again["pushed"]), ([], False))
        self.assertEqual(len(self.pushes), 1)

    def test_the_script_dry_runs_by_default_logs_each_removed_slug_and_applies_on_request(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("cleanup_done_order", Path(__file__).resolve().parents[1] / "scripts" / "cleanup_done_order.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            mod.main(["--root", str(self.root)], push=lambda r=None: self.pushes.append("script"))
        self.assertIn("DRY RUN", out.getvalue())
        self.assertIn("would remove 1: alpha", out.getvalue())
        self.assertEqual(len(self.order()), 5)
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            mod.main(["--root", str(self.root), "--apply"], push=lambda r=None: self.pushes.append("script"))
        self.assertIn("removed 2: charlie", out.getvalue())
        self.assertEqual((self.order(), self.pushes), (["bravo", "delta", "not-a-feature"], ["script"]))


@unittest.skipIf(appmod is None, "flask and markdown are not installed")
class RouteTests(Base):
    def setUp(self):
        super().setUp()
        self.checklist("bravo", OPEN)
        self.client = appmod.create_app(self.root).test_client()

    def test_mark_done_that_completes_a_feature_removes_it_from_the_order_and_pushes(self):
        r = self.client.post("/api/features/bravo/checklist/FF-1/mark-done", json={"reason": "built outside the pipeline"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.order(), ["alpha", "charlie", "delta"])
        self.assertEqual(self.pushes, [{"alpha": 1, "charlie": 2, "delta": 3}])

    def test_undo_mark_and_add_item_bring_a_done_feature_back_at_the_bottom_and_a_refused_request_changes_nothing(self):
        self.client.post("/api/features/bravo/checklist/FF-1/mark-done", json={"reason": "built outside the pipeline"})
        r = self.client.post("/api/features/bravo/checklist/FF-1/unmark-done", json={})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.order(), ["alpha", "charlie", "delta", "bravo"])
        self.client.post("/api/features/bravo/checklist/FF-1/mark-done", json={"reason": "again"})
        n = len(self.pushes)
        r = self.client.post("/api/features/bravo/checklist/items", json={"title": "More work"})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.order()[-1], "bravo")
        self.assertEqual(len(self.pushes), n + 1)
        n = len(self.pushes)
        self.assertEqual(self.client.post("/api/features/bravo/checklist/items", json={"title": ""}).status_code, 400)
        self.assertEqual(len(self.pushes), n)

    def test_the_reorder_route_and_reads_never_trigger_the_hook(self):
        self.client.get("/api/features")
        self.assertEqual(self.pushes, [])


class PageWiringTests(unittest.TestCase):
    def test_the_sidebar_numbers_cards_only_through_rankMap_so_a_done_feature_shows_no_rank(self):
        html = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("featureOrder.rankMap(features,order)"), 2, "list view and Sort view")
        self.assertNotIn("order.map((s,i)=>[s,i+1])", html)
        self.assertNotIn("cardHtml(f,i+1,true)", html)
