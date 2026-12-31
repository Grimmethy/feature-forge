"""Tests for server/core/refusal_retry.py. In-memory data only; no file or network access."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core", "..", ".."))

from server.core import refusal_retry as rr  # noqa: E402

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
WIN = 24
KEY = "FF-4/4c"


def row(outcome, hours_ago, key=KEY):
    return {"key": key, "outcome": outcome, "ts": NOW - timedelta(hours=hours_ago)}


class BlocksRedecisionTests(unittest.TestCase):
    def test_refused_fixable_unblocked_when_precondition_ok(self):
        self.assertFalse(rr.blocks_redecision([row(rr.REFUSED_FIXABLE, 1)], KEY, NOW, WIN, True))

    def test_refused_fixable_blocked_when_precondition_fails(self):
        self.assertTrue(rr.blocks_redecision([row(rr.REFUSED_FIXABLE, 1)], KEY, NOW, WIN, False))

    def test_error_blocked_when_precondition_ok(self):
        self.assertTrue(rr.blocks_redecision([row(rr.ERROR, 1)], KEY, NOW, WIN, True))

    def test_error_blocked_at_start_and_near_end_of_window(self):
        for hours_ago in (0, 23.9):
            with self.subTest(hours_ago=hours_ago):
                self.assertTrue(rr.blocks_redecision([row(rr.ERROR, hours_ago)], KEY, NOW, WIN, False))

    def test_filed_blocks(self):
        self.assertTrue(rr.blocks_redecision([row(rr.FILED, 5)], KEY, NOW, WIN, True))

    def test_rows_outside_window_do_not_block(self):
        self.assertFalse(rr.blocks_redecision([row(rr.FILED, 25), row(rr.ERROR, 30)], KEY, NOW, WIN, False))

    def test_rows_for_other_keys_do_not_block(self):
        self.assertFalse(rr.blocks_redecision([row(rr.FILED, 1, key="FF-9")], KEY, NOW, WIN, False))

    def test_unknown_outcome_blocks(self):
        self.assertTrue(rr.blocks_redecision([row("mystery", 1)], KEY, NOW, WIN, True))

    def test_empty_rows_do_not_block(self):
        self.assertFalse(rr.blocks_redecision([], KEY, NOW, WIN, False))


class ClearOwnerNoteTests(unittest.TestCase):
    def test_prefix_key_does_not_remove_longer_key_line(self):
        text = ("- 2026-12-24T11:00:00Z FF-20: OWNER: not filed automatically: x\n"
                "- 2026-12-24T11:00:00Z FF-2: OWNER: not filed automatically: y\n")
        self.assertEqual(rr.clear_owner_note(text, "FF-2"),
                         "- 2026-12-24T11:00:00Z FF-20: OWNER: not filed automatically: x\n")
        self.assertEqual(rr.clear_owner_note(text, "FF-20"),
                         "- 2026-12-24T11:00:00Z FF-2: OWNER: not filed automatically: y\n")

    def test_removes_exactly_one_matching_line(self):
        text = ("# Manager notes\n\n"
                "- 2026-12-24T11:00:00Z FF-4/4c: OWNER: not filed automatically: repo gone\n"
                "- 2026-12-24T11:00:00Z FF-5: OWNER: not filed automatically: other\n"
                "- 2026-12-24T11:01:00Z FF-4/4c: filed automatically\n")
        out = rr.clear_owner_note(text, "FF-4/4c")
        self.assertEqual(out, ("# Manager notes\n\n"
                               "- 2026-12-24T11:00:00Z FF-5: OWNER: not filed automatically: other\n"
                               "- 2026-12-24T11:01:00Z FF-4/4c: filed automatically\n"))

    def test_returns_input_when_nothing_matches(self):
        text = "- 2026-12-24T11:00:00Z FF-5: OWNER: not filed automatically: x\n"
        self.assertEqual(rr.clear_owner_note(text, "FF-4"), text)

    def test_line_without_owner_mark_is_kept(self):
        text = "- 2026-12-24T11:00:00Z FF-4/4c: filed automatically\n"
        self.assertEqual(rr.clear_owner_note(text, "FF-4/4c"), text)

    def test_key_glued_to_a_word_on_the_left_is_kept(self):
        text = "- 2026-12-24T11:00:00Z XFF-4: OWNER: not filed automatically: x\n"
        self.assertEqual(rr.clear_owner_note(text, "FF-4"), text)

    def test_key_followed_by_slash_suffix_is_kept(self):
        text = "- 2026-12-24T11:00:00Z FF-4/4c: OWNER: not filed automatically: x\n"
        self.assertEqual(rr.clear_owner_note(text, "FF-4"), text)

    def test_every_owner_line_for_the_key_is_removed(self):
        text = ("- ts FF-4: OWNER: not filed automatically: a\n"
                "- ts FF-5: OWNER: not filed automatically: b\n"
                "- ts FF-4: OWNER: not filed automatically: c\n")
        self.assertEqual(rr.clear_owner_note(text, "FF-4"),
                         "- ts FF-5: OWNER: not filed automatically: b\n")

    def test_keeps_final_line_without_newline(self):
        text = "keep one\n- ts FF-4: OWNER: not filed automatically: y"
        self.assertEqual(rr.clear_owner_note(text, "FF-4"), "keep one\n")


if __name__ == "__main__":
    unittest.main()
