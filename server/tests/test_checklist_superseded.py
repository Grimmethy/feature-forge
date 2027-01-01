"""Tests for the superseded-item logic in server/core/checklist.py: the 'superseded' tag set by the supersede op, by mark_done, and dropped by unmark_done.

These tests exist to catch regressions in the superseded-item handling that the JS-only mutant step missed on the Python side. Each test asserts a concrete
behaviour of the 'superseded' tag; removing any of the changed branches in server/core/checklist.py (the supersede op, mark_done's tags dict, unmark_done's
MARK_KEYS drop, or _clean_reason) makes one of these fail.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.core import checklist as cl, store

CHECKLIST = """# Checklist: Thing

- [ ] FF-1 Open step <!-- deps: -->
  Lead text.
  - [ ] 1a First piece
  - [ ] 1b Second piece
- [ ] FF-2 Open, filed <!-- task: adhoc-old-1 premium: true deps: -->
- [ ] FF-3 Open step <!-- deps: -->
  Another step.
  - [ ] 3a Only piece
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Thing", "x", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)

    def items(self):
        return {i["id"]: i for i in cl.items(cl.parse(store.read_file(self.slug, "checklist.md", self.root)))}

    def pieces(self, item="FF-1"):
        return {p["id"]: p for p in cl.pieces(self.items()[item])}

    def text(self):
        return store.read_file(self.slug, "checklist.md", self.root)

    def apply(self, *ops, only=None):
        return cl.apply(self.slug, {"ops": list(ops)}, only, self.root)


class SupersedeOpTests(Base):
    """Mutant gate: the supersede op must write the 'superseded' tag with a cleaned reason, not the raw input."""

    def test_supersede_sets_the_superseded_tag_with_a_cleaned_reason(self):
        self.apply({"op": "supersede", "id": "FF-1", "piece": "1a", "reason": "  done  elsewhere  "})
        piece = self.pieces()["1a"]
        self.assertIn("superseded", piece["meta"], "the superseded tag must be present on a superseded piece")
        self.assertEqual(piece["meta"]["superseded"], "done elsewhere", "the reason must be normalized (whitespace collapsed, trimmed)")
        self.assertEqual(piece["meta"]["manual"], "true", "a superseded piece is a hand tick")
        self.assertTrue(piece["ticked"], "a superseded piece is ticked")

    def test_supersede_refuses_an_empty_or_comment_marked_reason(self):
        for reason in (None, "", "   ", "a word: with a colon", "has <!-- mark", "ends --> here"):
            with self.subTest(reason=reason):
                with self.assertRaises(cl.ChecklistError) as ctx:
                    self.apply({"op": "supersede", "id": "FF-1", "piece": "1a", "reason": reason})
                self.assertIn("reason", str(ctx.exception).lower(), "refusal must mention the reason field")
        self.assertEqual(self.text(), CHECKLIST, "nothing is written when the reason is refused")

    def test_supersede_writes_the_marker_into_the_file(self):
        self.apply({"op": "supersede", "id": "FF-1", "piece": "1b", "reason": "not needed"})
        piece = self.pieces()["1b"]
        self.assertTrue(piece["ticked"])
        self.assertEqual(piece["meta"]["superseded"], "not needed")
        self.assertIn("superseded: not needed", self.text(), "the rendered file must carry the superseded marker")


class MarkDoneSupersededTests(Base):
    """Mutant gate: mark_done must include the 'superseded' tag in its output, with the reason cleaned."""

    def test_mark_done_includes_the_superseded_tag_with_a_cleaned_reason(self):
        meta = cl.mark_done(self.slug, "FF-2", "  built in   HUB0014  ", None, self.root, now="2026-12-01T06:00:00Z")
        it = self.items()["FF-2"]
        self.assertIn("superseded", it["meta"], "mark_done must set the superseded tag on a hand tick")
        self.assertEqual(meta["superseded"], "built in HUB0014", "the reason is normalized by mark_done")
        self.assertEqual(it["meta"]["manual"], "true")
        self.assertEqual(it["meta"]["marked"], "2026-12-01T06:00:00Z")
        self.assertNotIn("merged", it["meta"], "a hand mark never looks like a pipeline merge")
        self.assertTrue(it["ticked"])

    def test_mark_done_refuses_a_bad_reason_same_rules_as_supersede(self):
        for reason in ("", "   ", "a word: with a colon", "x" * 121):
            with self.subTest(reason=reason):
                with self.assertRaises(cl.ChecklistError) as ctx:
                    cl.mark_done(self.slug, "FF-2", reason, None, self.root, now="2026-12-01T06:00:00Z")
                self.assertIn("reason", str(ctx.exception).lower())


class UnmarkDoneDropsSupersededTests(Base):
    """Mutant gate: unmark_done must drop the 'superseded' tag (along with the other mark keys) from the undone target."""

    def test_unmark_done_drops_the_superseded_tag_along_with_the_other_mark_keys(self):
        cl.mark_done(self.slug, "FF-2", "built in HUB0014", "abc1234", self.root, now="2026-12-01T06:00:00Z")
        it = self.items()["FF-2"]
        self.assertEqual(sorted(it["meta"]), ["deps", "done-by", "manual", "marked", "premium", "superseded", "task"])
        cl.unmark_done(self.slug, "FF-2", self.root)
        it = self.items()["FF-2"]
        self.assertFalse(it["ticked"])
        dropped = {"manual", "superseded", "marked", "done-by"}
        self.assertFalse(dropped & set(it["meta"]), f"mark keys {dropped} must be removed, but {dropped & set(it['meta'])} remain")
        self.assertIn("deps", it["meta"])
        self.assertIn("task", it["meta"], "non-mark tags survive the undo")

    def test_unmark_done_is_refused_for_a_non_hand_tick(self):
        self.apply({"op": "supersede", "id": "FF-1", "piece": "1a", "reason": "nope"})
        piece = self.pieces()["1a"]
        self.assertTrue(piece["ticked"])
        self.assertIn("superseded", piece["meta"])
        with self.assertRaises(cl.ChecklistError) as ctx:
            cl.unmark_done(self.slug, "FF-1", self.root, piece="1a")
        self.assertIn("nothing to undo", str(ctx.exception))
        self.assertTrue(self.pieces()["1a"]["ticked"], "the piece stays ticked when the undo is refused")


class SupersededRoundTripTests(Base):
    """Mutant gate: a checklist carrying a superseded piece must round-trip byte-for-byte through parse/render."""

    def test_a_checklist_with_a_superseded_piece_round_trips(self):
        self.apply({"op": "supersede", "id": "FF-1", "piece": "1a", "reason": "done elsewhere"})
        text = self.text()
        self.assertIn("superseded: done elsewhere", text, "the rendered file must carry the superseded marker")
        self.assertEqual(cl.render(cl.parse(text)), text, "a checklist with a superseded piece must round-trip byte-for-byte")

    def test_a_checklist_with_a_mark_done_item_round_trips(self):
        cl.mark_done(self.slug, "FF-2", "built in HUB0014", None, self.root, now="2026-12-01T06:00:00Z")
        text = self.text()
        self.assertIn("superseded: built in HUB0014", text)
        self.assertEqual(cl.render(cl.parse(text)), text, "a checklist with a hand-marked item must round-trip byte-for-byte")


if __name__ == "__main__":
    unittest.main()
