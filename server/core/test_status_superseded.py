"""Tests for status._piece_complete and the superseded branch of status._classify."""
import unittest

from . import status


class TestPieceCompleteSuperseded(unittest.TestCase):
    def test_archived_superseded_with_superseded_by_is_complete(self):
        rec = {"terminalDisposition": "superseded", "superseded_by": "adhoc-other-1798658531245"}
        self.assertTrue(status._piece_complete("archived", rec))

    def test_archived_superseded_without_superseded_by_is_not_complete(self):
        self.assertFalse(status._piece_complete("archived", {"terminalDisposition": "superseded"}))
        self.assertFalse(status._piece_complete("archived", {"terminalDisposition": "superseded", "superseded_by": "   "}))

    def test_archived_with_superseded_by_but_lost_is_not_complete(self):
        rec = {"terminalDisposition": "lost", "superseded_by": "adhoc-other-1798658531245"}
        self.assertFalse(status._piece_complete("archived", rec))

    def test_merged_and_noop_pieces_still_complete(self):
        self.assertTrue(status._piece_complete("done", {"mergedAt": "2026-01-01T00:00:00Z"}))
        self.assertTrue(status._piece_complete("done", {"terminalDisposition": "noop"}))

    def test_classify_names_superseded_by_and_is_not_flagged_archived(self):
        rec = {"terminalDisposition": "superseded", "superseded_by": "adhoc-other-1798658531245"}
        label, reason, stamp, category = status._classify("archived", rec, "/nonexistent")
        self.assertEqual(label, "done by adhoc-other-1798658531245")
        self.assertIsNone(stamp)
        self.assertEqual(category, "superseded")
        self.assertNotIn("archived", label)

    def test_classify_archived_without_superseded_by_keeps_old_label(self):
        label, _reason, stamp, category = status._classify("archived", {"terminalDisposition": "superseded"}, "/nonexistent")
        self.assertEqual(label, "archived")
        self.assertIsNone(stamp)
        self.assertEqual(category, "archived")


if __name__ == "__main__":
    unittest.main()
