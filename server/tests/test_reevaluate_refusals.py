"""Tests for filing.reevaluate_refusals: a pure string transform, run on plain text with no files."""
import re
import unittest
from unittest import mock

from server.core import filing

NEW = "acme/widget"
REFUSAL = "- [ ] FF-2 refused: acme/widget is not a registered Agent Manager project\n"
OTHER = "- [ ] FF-3 refused: acme/other is not a registered Agent Manager project\n"
SUBSTR = "- [ ] FF-4 refused: acme/widget-legacy is not a registered Agent Manager project\n"
OWNER2 = "FF-2 OWNER: not filed automatically: acme/widget is not a registered Agent Manager project\n"
OWNER3 = "FF-3 OWNER: not filed automatically: acme/other is not a registered Agent Manager project\n"
STAMP = r"ARCHIVED \d{4}-\d{2}-\d{2}T[\d:.]+\+00:00: "


def _owner_lines(notes):
    return [l for l in notes.splitlines() if l.startswith("FF-") and "OWNER" in l and "ARCHIVED" not in l]


class ReevaluateRefusalsTests(unittest.TestCase):
    def test_matching_refusal_and_owner_note_are_cleared_and_archived(self):
        cl, notes, n = filing.reevaluate_refusals(REFUSAL + "- [ ] FF-1 plain\n", OWNER2 + "other line\n", NEW)
        self.assertEqual(cl, "- [ ] FF-1 plain\n")
        self.assertEqual(n, 1)
        self.assertEqual(_owner_lines(notes), [])
        self.assertIn("other line", notes)
        self.assertRegex(notes, STAMP + re.escape(REFUSAL.rstrip("\n")))
        self.assertRegex(notes, STAMP + re.escape(OWNER2.rstrip("\n")))

    def test_unrelated_and_substring_refusals_are_byte_identical_and_uncounted(self):
        cl_in = OTHER + SUBSTR
        notes_in = OWNER3 + "note\n"
        cl, notes, n = filing.reevaluate_refusals(cl_in, notes_in, NEW)
        self.assertEqual(cl, cl_in)
        self.assertEqual(n, 0)
        self.assertEqual(notes, notes_in)

    def test_only_matching_item_is_archived_when_two_present(self):
        cl, notes, n = filing.reevaluate_refusals(REFUSAL + OTHER, OWNER2 + OWNER3, NEW)
        self.assertEqual(cl, OTHER)
        self.assertEqual(n, 1)
        self.assertEqual(_owner_lines(notes), [OWNER3.rstrip("\n")])

    def test_no_matches_returns_inputs_unchanged(self):
        cl_in = "- [ ] FF-1 plain\n"
        notes_in = "x\n"
        self.assertEqual(filing.reevaluate_refusals(cl_in, notes_in, NEW), (cl_in, notes_in, 0))

    def test_owner_note_for_a_different_item_is_not_removed(self):
        owner20 = "FF-20 OWNER: not filed automatically: acme/widget is not a registered Agent Manager project\n"
        cl, notes, n = filing.reevaluate_refusals(REFUSAL, owner20, NEW)
        self.assertEqual(n, 1)
        self.assertIn(owner20, notes)

    def test_unparseable_refusal_line_is_kept_and_uncounted(self):
        cl_in = "- [ ] FF-5 refused: is not a registered Agent Manager project\n"
        cl, notes, n = filing.reevaluate_refusals(cl_in, "", NEW)
        self.assertEqual(cl, cl_in)
        self.assertEqual(n, 0)

    def test_no_file_io(self):
        with mock.patch("builtins.open", side_effect=OSError("no I/O")), \
                mock.patch.object(filing.store, "write_file", side_effect=OSError("no I/O")):
            cl, notes, n = filing.reevaluate_refusals(REFUSAL, OWNER2, NEW)
        self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
