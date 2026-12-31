"""The 'carried by hand' mark: a filed task taken out of the queue is not filed a second time while the mark is fresh."""
import tempfile
import unittest
from pathlib import Path

from server.core import checklist, manager, store

STAMP = "2026-12-14T10:00:00Z"
STAMP_EPOCH = 1797242400


class CarriedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Demo feature", "req", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist\n\n- [ ] FF-1 One <!-- task: adhoc-ff-1-x -->\n\n- [ ] FF-2 Two\n\n"
                         "- [ ] FF-3 Three\n  - [ ] 3a first <!-- task: adhoc-3a-x -->\n  - [ ] 3b second\n", self.root)

    def _meta(self, item_id, piece=None):
        it = next(i for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root))) if i["id"] == item_id)
        return next(p["meta"] for p in checklist.pieces(it) if p["id"] == piece) if piece else it["meta"]

    def test_mark_and_unmark_an_item_and_a_piece(self):
        checklist.set_carried(self.slug, "FF-1", True, self.root, now=STAMP)
        checklist.set_carried(self.slug, "FF-3", True, self.root, piece="3a", now=STAMP)
        self.assertEqual((self._meta("FF-1")["carried"], self._meta("FF-3", "3a")["carried"]), (STAMP, STAMP))
        self.assertEqual(self._meta("FF-1")["task"], "adhoc-ff-1-x")
        checklist.set_carried(self.slug, "FF-1", False, self.root)
        checklist.set_carried(self.slug, "FF-3", False, self.root, piece="3a")
        self.assertNotIn("carried", self._meta("FF-1"))
        self.assertNotIn("carried", self._meta("FF-3", "3a"))

    def test_an_unfiled_item_or_piece_cannot_be_marked(self):
        for item, piece in (("FF-2", None), ("FF-3", "3b")):
            with self.assertRaises(checklist.ChecklistError):
                checklist.set_carried(self.slug, item, True, self.root, piece=piece)

    def test_the_mark_lasts_24_hours(self):
        meta = {"carried": STAMP}
        self.assertTrue(checklist.is_carried(meta, STAMP_EPOCH + 24 * 3600 - 1))
        self.assertFalse(checklist.is_carried(meta, STAMP_EPOCH + 24 * 3600))
        self.assertFalse(checklist.is_carried({}, STAMP_EPOCH))
        self.assertFalse(checklist.is_carried({"carried": "soon"}, STAMP_EPOCH))

    def test_a_missing_task_is_left_alone_while_carried_and_filed_again_without_the_mark(self):
        def decide(label, facts):
            return manager.decide(label, None, 1.0, {}, None, facts)["outcome"]
        self.assertEqual(decide(None, {"carried": True}), "ok")
        self.assertEqual(decide(None, {"carried": True, "refiled": 1}), "ok")
        self.assertEqual(decide(None, {"carried": False}), "refile")
        self.assertEqual(manager.decide("done", {"mergedAt": "x"}, 1.0, {}, None, {"carried": True})["outcome"], "tick")



class CarriedRouteTests(unittest.TestCase):
    def setUp(self):
        try:
            from server import app as appmod
        except ImportError:
            self.skipTest("flask or markdown is not installed")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = appmod.create_app(self.root).test_client()
        self.slug = store.create_feature("Demo feature", "req", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist\n\n- [ ] FF-1 One <!-- task: adhoc-ff-1-x -->\n\n- [ ] FF-2 Two\n", self.root)

    def post(self, item, body):
        return self.client.post(f"/api/features/{self.slug}/checklist/{item}/carried", json=body)

    def test_the_route_marks_and_refuses_what_it_cannot_mark(self):
        r = self.post("FF-1", {"value": True})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn("carried", r.get_json()["meta"])
        self.assertEqual(self.post("FF-2", {"value": True}).status_code, 400)
        self.assertEqual(self.post("FF-1", {"value": "yes"}).status_code, 400)
        self.assertNotIn("carried", self.post("FF-1", {"value": False}).get_json()["meta"])


if __name__ == "__main__":
    unittest.main()
