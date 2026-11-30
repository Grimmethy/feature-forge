"""Tests for server/core/checklist_deps.py: one list of dependency ids from what the form (text) or the API (a list) sends."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core.checklist_deps import normalize_deps


class NormalizeDepsTests(unittest.TestCase):
    def test_text_is_split_on_commas_and_spaces_and_never_into_letters(self):
        self.assertEqual(normalize_deps("FF-1"), ["FF-1"])
        self.assertEqual(normalize_deps("FF-1, FF-3"), ["FF-1", "FF-3"])
        self.assertEqual(normalize_deps(" FF-2\tFF-3 ,, "), ["FF-2", "FF-3"])

    def test_nothing_given_is_an_empty_list(self):
        for value in (None, "", "   ", [], ["", "  "]):
            self.assertEqual(normalize_deps(value), [], repr(value))

    def test_a_list_keeps_its_text_entries_stripped(self):
        self.assertEqual(normalize_deps([" FF-1 ", "FF-2"]), ["FF-1", "FF-2"])

    def test_any_other_type_or_a_non_text_entry_is_refused(self):
        for value in (5, {"a": 1}, ("FF-1",), ["FF-1", 7], [None], True):
            with self.assertRaises(ValueError, msg=repr(value)):
                normalize_deps(value)


if __name__ == "__main__":
    unittest.main()
