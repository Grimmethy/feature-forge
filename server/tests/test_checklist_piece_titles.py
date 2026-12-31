"""Tests for the piece title helpers in server/core/proposal_titles.py.

Pure function calls only: no file, network or service access.
"""
import os
import sys
import unittest

# Put server/ on the path so `core` imports without a package setup.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core import proposal_titles as pt  # noqa: E402


class IdPatternTests(unittest.TestCase):
    def test_id_pattern_matches_1a_and_2b(self):
        self.assertIsNotNone(pt.ID_RE.match("1a"))
        self.assertIsNotNone(pt.ID_RE.match("2b"))

    def test_id_pattern_rejects_10x(self):
        self.assertIsNone(pt.ID_RE.match("10x"))


class SentenceCutTests(unittest.TestCase):
    def test_keeps_1_2_intact(self):
        self.assertEqual(pt.title_from_body("1.2 apply the fix"), "1.2 apply the fix")

    def test_cuts_at_full_stop_followed_by_whitespace(self):
        self.assertEqual(pt.title_from_body("Add the helper. Then test it."), "Add the helper")

    def test_cuts_at_colon(self):
        self.assertEqual(pt.title_from_body("Fix login: the cookie expires"), "Fix login")


class IdTitleTests(unittest.TestCase):
    def test_id_title_takes_first_sentence_of_body(self):
        title, reason = pt.resolve_piece_title("1a", "1a", "Add the helper. More detail here.")
        self.assertEqual(title, "Add the helper")
        self.assertIsNone(reason)

    def test_real_title_passes_through_unchanged(self):
        self.assertEqual(
            pt.resolve_piece_title("Create helper module", "1a", "Body text."),
            ("Create helper module", None),
        )


class EmptyBodyTests(unittest.TestCase):
    def test_empty_body_is_refused_with_reason(self):
        title, reason = pt.resolve_piece_title("1a", "1a", "")
        self.assertIsNone(title)
        self.assertIsInstance(reason, str)
        self.assertTrue(reason.strip())

    def test_derived_title_over_limit_is_refused(self):
        long_body = "x" * (pt.MAX_TITLE_LENGTH + 1)
        title, reason = pt.resolve_piece_title("1a", "1a", long_body)
        self.assertIsNone(title)
        self.assertTrue(reason)


if __name__ == "__main__":
    unittest.main()
