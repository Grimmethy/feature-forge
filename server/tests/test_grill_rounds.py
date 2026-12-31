"""Tests for grill.proposal_rounds_from_session: every round's checklist-diff, forward order.

No model call and no network: transcript and load_meta are patched with constructed data.
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.core import grill


def block(ops):
    return "Here is the change:\n```checklist-diff\n" + json.dumps({"ops": ops}) + "\n```"


def assistant(text):
    return {"role": "assistant", "text": text}


class ProposalRoundsTests(unittest.TestCase):
    def read(self, transcript, node="feature"):
        with mock.patch.object(grill, "transcript", return_value=transcript), \
                mock.patch.object(grill, "load_meta", return_value={"node": node}):
            return grill.proposal_rounds_from_session("slug", "sid", None)

    def test_three_rounds_in_forward_order_with_forward_ids(self):
        transcript = [
            assistant(block([{"op": "add", "title": "Alpha"}, {"op": "add", "title": "Beta"}])),
            assistant(block([{"op": "add", "title": "Gamma"}])),
            assistant(block([{"op": "change", "id": "X", "title": "Delta"}])),
        ]
        result = self.read(transcript)
        self.assertEqual([r["round"] for r in result["rounds"]], [1, 2, 3])
        ops = [op for r in result["rounds"] for op in r["operations"]]
        self.assertEqual([op["id"] for op in ops], ["FF-1", "FF-2", "FF-3", "FF-4"])
        self.assertEqual([(op["round"], op["position"]) for op in ops], [(1, 1), (1, 2), (2, 1), (3, 1)])
        self.assertEqual(result["warnings"], [])

    def test_duplicate_titles_across_rounds_are_both_kept(self):
        transcript = [
            assistant(block([{"op": "add", "title": "Add retry"}])),
            assistant(block([{"op": "add", "title": "Add retry"}])),
        ]
        result = self.read(transcript)
        ops = [op for r in result["rounds"] for op in r["operations"]]
        self.assertEqual(len(ops), 2)
        self.assertEqual({op["title"] for op in ops}, {"Add retry"})
        self.assertEqual([(op["round"], op["position"]) for op in ops], [(1, 1), (2, 1)])
        self.assertEqual([op["id"] for op in ops], ["FF-1", "FF-2"])

    def test_malformed_middle_round_warns_and_outer_rounds_survive(self):
        transcript = [
            assistant(block([{"op": "add", "title": "First"}])),
            assistant("```checklist-diff\n{not json}\n```"),
            assistant(block([{"op": "add", "title": "Third"}])),
        ]
        result = self.read(transcript)
        self.assertEqual([r["round"] for r in result["rounds"]], [1, 3])
        titles = [op["title"] for r in result["rounds"] for op in r["operations"]]
        self.assertEqual(titles, ["First", "Third"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(result["warnings"][0]["round"], 2)
        self.assertIn("round 2", result["warnings"][0]["message"])

    def test_proposal_from_session_unchanged_on_same_transcript(self):
        transcript = [
            assistant(block([{"op": "add", "title": "Alpha"}])),
            assistant(block([{"op": "change", "id": "X", "title": "Delta"}])),
        ]
        with mock.patch.object(grill, "transcript", return_value=transcript), \
                mock.patch.object(grill, "load_meta", return_value={"node": "feature"}):
            single = grill.proposal_from_session("slug", "sid", None)
        self.assertEqual(single["ops"], [{"op": "change", "id": "X", "title": "Delta"}])
        self.assertNotIn("warning", single)

    def test_each_round_is_retargeted_for_its_node(self):
        transcript = [
            assistant(block([{"op": "add", "title": "Same item"}])),
            assistant(block([{"op": "add", "title": "Other"}])),
        ]
        calls = []

        def fake_retarget(proposal, slug, node, root=None):
            calls.append(node)
            if proposal["ops"][0]["title"] == "Same item":
                proposal["ops"][0] = {"op": "change", "id": node, "title": "Same item"}
            return proposal

        with mock.patch.object(grill, "retarget_item_proposal", side_effect=fake_retarget):
            result = self.read(transcript, node="item-1")
        self.assertEqual(calls, ["item-1", "item-1"])
        kinds = [op["kind"] for r in result["rounds"] for op in r["operations"]]
        self.assertEqual(kinds, ["change", "add"])


if __name__ == "__main__":
    unittest.main()
