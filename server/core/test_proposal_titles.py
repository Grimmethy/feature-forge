"""Tests for proposal_titles.normalise_title."""
import unittest

from server.core.proposal_titles import normalise_title


class TestProposalTitles(unittest.TestCase):
    def test_strip_prefix_with_colon(self):
        """FF-3: x should become x."""
        title, reason = normalise_title("FF-3: x")
        self.assertEqual(title, "x")
        self.assertIsNone(reason)

    def test_strip_prefix_with_space(self):
        """FF-3 x should become x."""
        title, reason = normalise_title("FF-3 x")
        self.assertEqual(title, "x")
        self.assertIsNone(reason)

    def test_no_strip_ffx_prefix(self):
        """FFX-3 y should not be stripped."""
        title, reason = normalise_title("FFX-3 y")
        self.assertEqual(title, "FFX-3 y")
        self.assertIsNone(reason)

    def test_ff3_alone_is_empty(self):
        """FF-3 alone should be refused as empty."""
        title, reason = normalise_title("FF-3")
        self.assertIsNone(title)
        self.assertIn("empty", reason)
        self.assertIn("FF-3", reason)

    def test_empty_title(self):
        """Empty or whitespace-only title should be refused."""
        title, reason = normalise_title("")
        self.assertIsNone(title)
        self.assertIn("empty", reason)

    def test_too_long_title(self):
        """Title over 120 characters should be refused with length in message."""
        long_title = "x" * 121
        title, reason = normalise_title(long_title)
        self.assertIsNone(title)
        self.assertIn("121 characters", reason)
        self.assertIn("max 120", reason)

    def test_comment_mark_refusal(self):
        """Title with comment mark should be refused with mark named."""
        title, reason = normalise_title("x <!-- comment --> y")
        self.assertIsNone(title)
        self.assertIn("<!--", reason)
        self.assertIn("comment mark", reason)

    def test_op_label_shortened_for_long_title(self):
        """Op label should be shortened when original title is > 40 chars."""
        long_title = "x" * 150
        title, reason = normalise_title(long_title)
        self.assertIsNone(title)
        # The shortened op label (40 chars) should appear in the message
        self.assertIn("x" * 39 + "…", reason)


if __name__ == "__main__":
    unittest.main()
