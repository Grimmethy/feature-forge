"""Tests for server/core/proposal_resolve.py."""
import unittest

from . import proposal_resolve
from . import checklist


class TestResolveProposal(unittest.TestCase):
    def test_simple_chain(self):
        """Three-item chained proposal: 2 depends on 1, 3 depends on 2."""
        proposal = {
            "ops": [
                {"op": "add", "title": "FF-1: First item", "deps": []},
                {"op": "add", "title": "FF-2: Second item", "deps": ["FF-1"]},
                {"op": "add", "title": "FF-3: Third item", "deps": ["FF-2"]},
            ]
        }
        result = proposal_resolve.resolve_proposal(proposal, items=[])
        # Ids should be assigned in order: FF-1, FF-2, FF-3.
        self.assertEqual(result["resolved"][0]["id"], "FF-1")
        self.assertEqual(result["resolved"][1]["id"], "FF-2")
        self.assertEqual(result["resolved"][2]["id"], "FF-3")
        # Deps should be resolved.
        self.assertEqual(result["resolved"][1]["deps"], ["FF-1"])
        self.assertEqual(result["resolved"][2]["deps"], ["FF-2"])
        # Titles should have prefix stripped.
        self.assertEqual(result["resolved"][0]["title"], "First item")
        self.assertEqual(result["resolved"][1]["title"], "Second item")
        self.assertEqual(result["resolved"][2]["title"], "Third item")
        # FF-n to id mapping.
        self.assertEqual(result["ff_to_id"]["FF-1"], "FF-1")
        self.assertEqual(result["ff_to_id"]["FF-2"], "FF-2")
        self.assertEqual(result["ff_to_id"]["FF-3"], "FF-3")

    def test_ids_start_higher_when_list_has_items(self):
        """If the list already has items, ids start after the highest existing one."""
        existing_items = [
            {"id": "FF-5", "title": "Existing 5"},
            {"id": "FF-6", "title": "Existing 6"},
        ]
        proposal = {
            "ops": [
                {"op": "add", "title": "FF-1: New 1", "deps": []},
                # Deps use the assigned ids (FF-7), not the model's FF-n numbers.
                {"op": "add", "title": "FF-2: New 2", "deps": ["FF-7"]},
            ]
        }
        result = proposal_resolve.resolve_proposal(proposal, items=existing_items)
        # Ids should start at FF-7.
        self.assertEqual(result["resolved"][0]["id"], "FF-7")
        self.assertEqual(result["resolved"][1]["id"], "FF-8")
        # FF-n mapping should map model's FF-1/FF-2 to FF-7/FF-8.
        self.assertEqual(result["ff_to_id"]["FF-1"], "FF-7")
        self.assertEqual(result["ff_to_id"]["FF-2"], "FF-8")

    def test_forward_dependency_refused(self):
        """An op depending on a later op (forward ref) is refused."""
        proposal = {
            "ops": [
                {"op": "add", "title": "First", "deps": ["FF-2"]},  # FF-2 doesn't exist yet
                {"op": "add", "title": "Second", "deps": []},
            ]
        }
        with self.assertRaises(ValueError) as ctx:
            proposal_resolve.resolve_proposal(proposal, items=[])
        self.assertIn("First", str(ctx.exception))
        self.assertIn("FF-2", str(ctx.exception))

    def test_unknown_dependency_refused(self):
        """An op depending on an id that never appears is refused."""
        proposal = {
            "ops": [
                {"op": "add", "title": "First", "deps": ["FF-99"]},  # FF-99 never assigned
            ]
        }
        with self.assertRaises(ValueError) as ctx:
            proposal_resolve.resolve_proposal(proposal, items=[])
        self.assertIn("First", str(ctx.exception))
        self.assertIn("FF-99", str(ctx.exception))

    def test_piece_level_dependency_raises_proposal_dependency_error(self):
        """A piece-level dependency such as FF-1b raises ProposalDependencyError."""
        proposal = {
            "ops": [
                {"op": "add", "title": "First", "deps": ["FF-1b"]},
            ]
        }
        with self.assertRaises(proposal_resolve.ProposalDependencyError) as ctx:
            proposal_resolve.resolve_proposal(proposal, items=[])
        self.assertIn("dependencies must be whole items like FF-1", str(ctx.exception))
        self.assertIn("FF-1b", str(ctx.exception))

    def test_real_list_not_mutated(self):
        """The input items list is not mutated by resolve_proposal."""
        original_items = [
            {"id": "FF-1", "title": "Original 1"},
            {"id": "FF-2", "title": "Original 2"},
        ]
        original_copy = list(original_items)
        proposal = {"ops": [{"op": "add", "title": "New", "deps": []}]}
        proposal_resolve.resolve_proposal(proposal, items=original_items)
        # The original list should be unchanged.
        self.assertEqual(original_items, original_copy)


class TestRemapDeps(unittest.TestCase):
    def test_remap_strips_prefix_and_maps_deps(self):
        """remap_deps strips FF-n prefixes and maps deps to assigned ids."""
        proposal = {
            "ops": [
                {"op": "add", "title": "FF-1: First", "deps": []},
                {"op": "add", "title": "FF-2: Second", "deps": ["FF-1"]},
            ]
        }
        resolution = {
            "ff_to_id": {"FF-1": "FF-10", "FF-2": "FF-11"},
        }
        remapped = proposal_resolve.remap_deps(proposal, resolution)
        self.assertEqual(remapped["ops"][0]["title"], "First")
        self.assertEqual(remapped["ops"][0]["deps"], [])
        self.assertEqual(remapped["ops"][1]["title"], "Second")
        self.assertEqual(remapped["ops"][1]["deps"], ["FF-10"])


if __name__ == "__main__":
    unittest.main()
