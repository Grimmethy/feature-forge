"""Tests for core.switch_on_lint (unittest, stdlib only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import switch_on_lint  # noqa: E402

VALID = "Switch-on: safe -> the owner when the first real record is checked"


class SwitchOnLintTest(unittest.TestCase):
    def test_off_by_default_without_switch_on_line_is_a_problem(self):
        out = switch_on_lint.problems(["The new check is off by default."])
        self.assertEqual(len(out), 1)

    def test_off_by_default_with_valid_switch_on_line_is_not_a_problem(self):
        self.assertEqual(
            switch_on_lint.problems(["The new check is off by default.", VALID]), [])

    def test_item_without_trigger_words_is_not_a_problem(self):
        self.assertEqual(switch_on_lint.problems("Adds a column to the table."), [])

    def test_trigger_inside_double_quotes_is_not_a_problem(self):
        self.assertEqual(
            switch_on_lint.problems('The doc says "off by default" for the old tool.'), [])

    def test_trigger_on_quote_line_is_not_a_problem(self):
        self.assertEqual(switch_on_lint.problems("> it is off by default"), [])

    def test_trigger_in_fenced_code_is_not_a_problem(self):
        self.assertEqual(
            switch_on_lint.problems(["```", "off by default", "```"]), [])

    def test_trigger_about_existing_thing_is_not_a_problem(self):
        self.assertEqual(
            switch_on_lint.problems("The existing check runs in dry-run."), [])

    def test_problem_message_contains_example_line(self):
        out = switch_on_lint.problems("It starts switched off.")
        self.assertEqual(len(out), 1)
        self.assertIn("Switch-on: ask -> <who> when <event>", out[0])

    def test_non_matching_switch_on_line_is_still_a_problem(self):
        self.assertEqual(len(switch_on_lint.problems(["Practice first.", "Switch-on: safe -> the owner"])), 1)
        self.assertEqual(len(switch_on_lint.problems(["Practice first.", "Switch-on: safe when ready"])), 1)

    def test_dry_run_and_practice_first_are_triggers(self):
        self.assertEqual(len(switch_on_lint.problems("Runs in dry run.")), 1)
        self.assertEqual(len(switch_on_lint.problems("Practice first on one repo.")), 1)

    def test_does_not_mutate_input(self):
        body = ["off by default"]
        switch_on_lint.problems(body)
        self.assertEqual(body, ["off by default"])


if __name__ == "__main__":
    unittest.main()
