"""Unit tests for server/core/checklist_deps.py."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.core.checklist_deps import normalize_deps, validate_deps

MSG = "deps must be a string or a list of strings"


class NormalizeDepsTests(unittest.TestCase):
    def test_none(self):
        self.assertEqual(normalize_deps(None), [])

    def test_empty_and_whitespace(self):
        for v in ("", "   ", "\t\n", " , , "):
            self.assertEqual(normalize_deps(v), [], repr(v))

    def test_splitting(self):
        self.assertEqual(normalize_deps("a,b"), ["a", "b"])
        self.assertEqual(normalize_deps("a b\tc"), ["a", "b", "c"])
        self.assertEqual(normalize_deps(" a, b  c ,,"), ["a", "b", "c"])

    def test_string_dedupe_in_order(self):
        self.assertEqual(normalize_deps("b, a  b,,c a"), ["b", "a", "c"])

    def test_list_dedupe_in_order(self):
        self.assertEqual(normalize_deps(["b", "a", "b", " a "]), ["b", "a"])

    def test_list_stripping(self):
        self.assertEqual(normalize_deps([" FF-1 ", "", "  ", "FF-2"]), ["FF-1", "FF-2"])

    def test_list_entries_are_stringified(self):
        self.assertEqual(normalize_deps(["FF-1", 7]), ["FF-1", "7"])
        self.assertEqual(normalize_deps([None]), ["None"])

    def test_invalid_types_raise(self):
        for v in (7, {}, ("a",), True):
            with self.assertRaises(ValueError, msg=repr(v)) as cm:
                normalize_deps(v)
            self.assertEqual(str(cm.exception), MSG)


class ValidateDepsTests(unittest.TestCase):
    def test_all_known(self):
        self.assertEqual(validate_deps(["A", "B"], {"A", "B", "C"}), [])

    def test_unknown_in_input_order(self):
        self.assertEqual(validate_deps(["Z", "A", "Y"], {"A"}), ["Z", "Y"])

    def test_empty_ids(self):
        self.assertEqual(validate_deps([], {"A"}), [])
        self.assertEqual(validate_deps([], []), [])

    def test_empty_known(self):
        self.assertEqual(validate_deps(["A", "B"], []), ["A", "B"])

    def test_known_container_types(self):
        for known in (["A"], {"A"}, ("A",)):
            self.assertEqual(validate_deps(["A", "B"], known), ["B"], repr(known))

    def test_duplicate_unknown_preserved(self):
        self.assertEqual(validate_deps(["A", "B", "A"], {"B"}), ["A", "A"])


if __name__ == "__main__":
    unittest.main()
