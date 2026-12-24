"""Tests for marking a checklist item done by hand and undoing it (server/core/checklist.py mark_done / unmark_done and their routes)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist, store

CHECKLIST = """# Checklist: Thing

- [ ] FF-1 Open, filed <!-- task: adhoc-old-1796000000001 premium: true deps: -->
  Body line kept.
- [x] FF-2 Merged by the pipeline <!-- task: adhoc-m-1796000000002 merged: 2026-12-01T01:00:00Z deps: -->
- [x] FF-3 Older hand tick <!-- manual: true merged: abc1234 -->
- [ ] FF-4 Open, not filed <!-- deps: -->
"""
NOW = "2026-12-01T06:00:00Z"

try:
    from server import app as appmod
except ImportError:
    appmod = None


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.slug = store.create_feature("Thing", "x", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)

    def items(self):
        return {i["id"]: i for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))}

    def text(self):
        return store.read_file(self.slug, "checklist.md", self.root)


class MarkDoneTests(Base):
    def test_mark_done_ticks_the_item_with_the_reason_the_time_and_the_optional_ref_and_keeps_everything_else(self):
        meta = checklist.mark_done(self.slug, "FF-1", "  built in   HUB0014, see main ", "adhoc-carried-1796000000101", self.root, now=NOW)
        it = self.items()["FF-1"]
        self.assertTrue(it["ticked"])
        self.assertEqual((it["meta"]["manual"], it["meta"]["superseded"], it["meta"]["marked"], it["meta"]["done-by"]), ("true", "built in HUB0014, see main", NOW, "adhoc-carried-1796000000101"))
        self.assertEqual((it["meta"]["task"], it["meta"]["premium"]), ("adhoc-old-1796000000001", "true"), "the item's own tags are kept")
        self.assertEqual(it["body"], ["Body line kept."])
        self.assertEqual(meta["superseded"], "built in HUB0014, see main")
        self.assertNotIn("merged", it["meta"], "a hand mark never looks like a pipeline merge")
        checklist.mark_done(self.slug, "FF-4", "done outside the pipeline", None, self.root, now=NOW)
        self.assertNotIn("done-by", self.items()["FF-4"]["meta"])
        self.assertEqual(self.items()["FF-2"]["meta"]["merged"], "2026-12-01T01:00:00Z", "other items are untouched")

    def test_refused_and_nothing_written_already_done_no_reason_a_bad_reason_a_bad_ref_or_no_such_item(self):
        before = self.text()
        cases = (("FF-2", "x", None, "already done"), ("FF-1", "", None, "needs a reason"), ("FF-1", "   ", None, "needs a reason"),
                 ("FF-1", "see task: 12", None, "colon"), ("FF-1", "a --> b", None, "comment"), ("FF-1", "y" * 121, None, "at most"),
                 ("FF-1", "ok", "two words", "one word"), ("FF-1", "ok", "ab", "one word"), ("FF-1", "ok", "bad:ref", "one word"),
                 ("FF-9", "ok", None, "no such item"))
        for item, reason, ref, words in cases:
            with self.assertRaises(checklist.ChecklistError, msg=(item, reason, ref)) as cm:
                checklist.mark_done(self.slug, item, reason, ref, self.root, now=NOW)
            self.assertIn(words, str(cm.exception))
        self.assertEqual(self.text(), before)

    def test_undo_reopens_the_item_and_removes_only_the_mark_tags(self):
        checklist.mark_done(self.slug, "FF-1", "done by hand", "abc1234", self.root, now=NOW)
        meta = checklist.unmark_done(self.slug, "FF-1", self.root)
        it = self.items()["FF-1"]
        self.assertFalse(it["ticked"])
        self.assertEqual(sorted(it["meta"]), ["deps", "premium", "task"])
        self.assertEqual(sorted(meta), ["deps", "premium", "task"])
        self.assertEqual(self.text(), CHECKLIST, "mark then undo gives back the same file")

    def test_undo_is_refused_for_a_pipeline_tick_an_older_hand_tick_and_an_open_item(self):
        before = self.text()
        for item in ("FF-2", "FF-3", "FF-4"):
            with self.assertRaises(checklist.ChecklistError) as cm:
                checklist.unmark_done(self.slug, item, self.root)
            self.assertIn("nothing to undo", str(cm.exception))
        self.assertEqual(self.text(), before)


try:
    from server import app as appmod
except ImportError:
    appmod = None


@unittest.skipIf(appmod is None, "flask is not installed")
class MarkDoneRouteTests(Base):
    def test_the_routes_mark_refuse_with_400_and_undo(self):
        client = appmod.create_app(self.root).test_client()
        base = f"/api/features/{self.slug}/checklist"
        r = client.post(f"{base}/FF-1/mark-done", json={"reason": "done in HUB0014", "ref": "abc1234"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.get_json()["id"], r.get_json()["meta"]["done-by"]), ("FF-1", "abc1234"))
        self.assertTrue(self.items()["FF-1"]["ticked"])
        row = [x for x in client.get(base).get_json() if x["id"] == "FF-1"][0]
        self.assertEqual((row["ticked"], row["meta"]["manual"], row["meta"]["superseded"]), (True, "true", "done in HUB0014"))
        self.assertEqual(client.post(f"{base}/FF-1/mark-done", json={"reason": "again"}).status_code, 400)
        self.assertEqual(client.post(f"{base}/FF-4/mark-done", json={}).status_code, 400)
        self.assertEqual(client.post(f"{base}/FF-2/unmark-done").status_code, 400)
        self.assertEqual(client.post(f"{base}/FF-1/unmark-done").status_code, 200)
        self.assertFalse(self.items()["FF-1"]["ticked"])


if __name__ == "__main__":
    unittest.main()


PIECES = """# Checklist: Thing

- [ ] FF-1 Step with pieces <!-- deps: -->
  Lead text of the step.
  - [x] 1a Built by the pipeline <!-- task: adhoc-a-1796000000001 merged: 2026-12-01T01:00:00Z -->
  - [ ] 1b Carried by hand, never logged <!-- task: adhoc-b-1796000000002 -->
    Text of piece 1b.
  - [ ] 1c Still open <!-- task: adhoc-c-1796000000003 -->
- [ ] FF-2 Plain item <!-- deps: -->
"""


class MarkPieceTests(Base):
    def setUp(self):
        super().setUp()
        store.write_file(self.slug, "checklist.md", PIECES, self.root)

    def pieces(self, item="FF-1"):
        return {p["id"]: p for p in checklist.pieces(self.items()[item])}

    def test_marking_one_piece_ticks_only_that_piece_keeps_its_task_tag_and_text_and_leaves_the_item_open(self):
        meta = checklist.mark_done(self.slug, "FF-1", "carried by hand and merged", "adhoc-carry-1796000000102", self.root, now=NOW, piece="1b")
        p = self.pieces()
        self.assertTrue(p["1b"]["ticked"])
        self.assertEqual((p["1b"]["meta"]["task"], p["1b"]["meta"]["manual"], p["1b"]["meta"]["superseded"], p["1b"]["meta"]["marked"], p["1b"]["meta"]["done-by"]),
                         ("adhoc-b-1796000000002", "true", "carried by hand and merged", NOW, "adhoc-carry-1796000000102"))
        self.assertEqual(meta["done-by"], "adhoc-carry-1796000000102")
        self.assertNotIn("merged", p["1b"]["meta"])
        self.assertIn("Text of piece 1b.", self.text())
        self.assertFalse(p["1c"]["ticked"])
        self.assertEqual(p["1a"]["meta"]["merged"], "2026-12-01T01:00:00Z")
        self.assertFalse(self.items()["FF-1"]["ticked"], "one piece is still open")
        self.assertNotIn("manual", self.items()["FF-1"]["meta"])

    def test_marking_the_last_open_piece_ticks_the_item_and_undoing_that_piece_opens_both_again(self):
        checklist.mark_done(self.slug, "FF-1", "done one", None, self.root, now=NOW, piece="1b")
        checklist.mark_done(self.slug, "FF-1", "done two", None, self.root, now=NOW, piece="1c")
        it = self.items()["FF-1"]
        self.assertTrue(it["ticked"])
        self.assertEqual((it["meta"]["manual"], it["meta"]["stepped-by"]), ("true", "1c"))
        checklist.unmark_done(self.slug, "FF-1", self.root, piece="1b")           # one piece is open again, so the step is too
        self.assertFalse(self.items()["FF-1"]["ticked"])
        self.assertEqual(sorted(self.items()["FF-1"]["meta"]), ["deps"])
        self.assertFalse(self.pieces()["1b"]["ticked"])
        checklist.unmark_done(self.slug, "FF-1", self.root, piece="1c")
        it = self.items()["FF-1"]
        self.assertFalse(it["ticked"])
        self.assertEqual(sorted(it["meta"]), ["deps"])
        self.assertEqual(self.text(), PIECES, "marking then undoing both pieces gives back the same file")

    def test_refused_for_pieces_and_nothing_written(self):
        before = self.text()
        for piece, reason, words in (("1a", "x", "already done"), ("1z", "x", "no piece"), ("1b", "", "needs a reason")):
            with self.assertRaises(checklist.ChecklistError) as cm:
                checklist.mark_done(self.slug, "FF-1", reason, None, self.root, now=NOW, piece=piece)
            self.assertIn(words, str(cm.exception))
        for piece in ("1a", "1b", "1z"):                                           # a pipeline tick, an open piece, no such piece
            with self.assertRaises(checklist.ChecklistError):
                checklist.unmark_done(self.slug, "FF-1", self.root, piece=piece)
        self.assertEqual(self.text(), before)

    @unittest.skipIf(appmod is None, "flask is not installed")
    def test_the_routes_take_a_piece(self):
        client = appmod.create_app(self.root).test_client()
        base = f"/api/features/{self.slug}/checklist/FF-1"
        r = client.post(f"{base}/mark-done", json={"reason": "carried", "ref": "abc1234", "piece": "1b"})
        self.assertEqual((r.status_code, r.get_json()["piece"], r.get_json()["meta"]["done-by"]), (200, "1b", "abc1234"))
        self.assertTrue(self.pieces()["1b"]["ticked"])
        self.assertEqual(client.post(f"{base}/mark-done", json={"reason": "x", "piece": 3}).status_code, 400)
        self.assertEqual(client.post(f"{base}/mark-done", json={"reason": "x", "piece": "1z"}).status_code, 400)
        self.assertEqual(client.post(f"{base}/unmark-done", json={"piece": "1b"}).status_code, 200)
        self.assertFalse(self.pieces()["1b"]["ticked"])
        self.assertEqual(client.post(f"{base}/unmark-done", json={"piece": "1a"}).status_code, 400)


class StepUndoTests(Base):
    def test_undoing_a_piece_reopens_a_step_the_sync_ticked_by_hand_marks_but_never_one_with_a_merge_time_or_its_own_mark(self):
        text = ("# Checklist: Thing\n\n"
                "- [x] FF-1 Ticked by the sync because its pieces were hand marked <!-- deps: manual: true -->\n"
                "  - [x] 1a Only <!-- manual: true marked: 2026-12-01T06:00:00Z superseded: done outside -->\n"
                "- [x] FF-2 Older hand tick with a merge reference <!-- deps: manual: true merged: abc1234 -->\n"
                "  - [x] 2a Hand marked later <!-- manual: true marked: 2026-12-01T06:00:00Z superseded: x -->\n"
                "- [x] FF-3 Marked itself <!-- deps: manual: true marked: 2026-12-01T06:00:00Z superseded: whole step done -->\n"
                "  - [x] 3a Hand marked <!-- manual: true marked: 2026-12-01T06:00:00Z superseded: x -->\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        for item, piece in (("FF-1", "1a"), ("FF-2", "2a"), ("FF-3", "3a")):
            checklist.unmark_done(self.slug, item, self.root, piece=piece)
        it = self.items()
        self.assertFalse(it["FF-1"]["ticked"])
        self.assertNotIn("manual", it["FF-1"]["meta"])
        self.assertTrue(it["FF-2"]["ticked"], "a step with a merge time stays")
        self.assertTrue(it["FF-3"]["ticked"], "a step with its own hand mark stays")
