"""Tests for server/core/decisions.py (pure decision-carry helpers)."""
import socket
import unittest
from unittest import mock

from server.core import decisions

A = {"piece": "1a", "date": "2026-01-02", "decision": "use postgres"}
B = {"piece": "1b", "date": "2026-01-03", "decision": "no cache"}
C = {"piece": "D1", "date": "2026-01-04", "decision": "ship friday"}


def loader(table):
    return lambda key: table.get(key)


class RecordDecisionTests(unittest.TestCase):
    def test_appends_and_leaves_input_unchanged(self):
        before = [dict(A)]
        snapshot = [dict(e) for e in before]
        out = decisions.record_decision(before, "1b", "2026-01-03", "no cache")
        self.assertEqual(before, snapshot)
        self.assertIsNot(out, before)
        self.assertEqual(out, [A, {"piece": "1b", "date": "2026-01-03", "decision": "no cache"}])


class CarriedDecisionsTests(unittest.TestCase):
    def test_earlier_pieces_then_dependency_pieces(self):
        table = {
            "1a": {"decisions": [A]},
            "1b": {"decisions": [B]},
            "DEP": {"pieces": ["D1"]},
            "D1": {"decisions": [C]},
        }
        item = {"pieces": ["1a", "1b"], "dependsOn": ["DEP"]}
        self.assertEqual(decisions.carried_decisions(item, loader(table)), [A, B, C])

    def test_cycle_terminates_and_each_entry_appears_once(self):
        table = {
            "X": {"pieces": ["1a"], "dependsOn": ["X"]},
            "1a": {"decisions": [A]},
        }
        item = {"id": "X", "pieces": ["1a"], "dependsOn": ["X"]}
        self.assertEqual(decisions.carried_decisions(item, loader(table)), [A])

    def test_piece_shared_with_dependency_is_counted_once(self):
        table = {
            "1a": {"decisions": [A]},
            "DEP": {"pieces": ["1a", "D1"]},
            "D1": {"decisions": [C]},
        }
        item = {"pieces": ["1a"], "dependsOn": ["DEP"]}
        self.assertEqual(decisions.carried_decisions(item, loader(table)), [A, C])

    def test_missing_record_contributes_nothing(self):
        item = {"pieces": ["gone"], "dependsOn": ["alsogone"]}
        self.assertEqual(decisions.carried_decisions(item, loader({})), [])


class RenderCarriedTests(unittest.TestCase):
    def test_empty_gives_empty_string(self):
        self.assertEqual(decisions.render_carried([]), "")

    def test_one_line_per_entry(self):
        self.assertEqual(
            decisions.render_carried([A, B]),
            "Carried from 1a (2026-01-02): use postgres\nCarried from 1b (2026-01-03): no cache",
        )


class NoIoTests(unittest.TestCase):
    def test_functions_do_no_io(self):
        table = {"1a": {"decisions": [A]}, "DEP": {"pieces": ["1a"]}}
        item = {"pieces": ["1a"], "dependsOn": ["DEP"]}
        with mock.patch("builtins.open", side_effect=AssertionError("open")), \
                mock.patch("socket.socket", side_effect=AssertionError("socket")):
            out = decisions.record_decision([], "1a", "2026-01-02", "x")
            carried = decisions.carried_decisions(item, loader(table))
            text = decisions.render_carried(carried)
        self.assertEqual(out[0]["piece"], "1a")
        self.assertEqual(carried, [A])
        self.assertEqual(text, "Carried from 1a (2026-01-02): use postgres")


if __name__ == "__main__":
    unittest.main()
