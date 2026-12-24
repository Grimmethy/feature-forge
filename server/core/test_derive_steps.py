"""Tests for server/core/derive_steps.py (pure; no filesystem, network, or model)."""
import sys
import unittest
from pathlib import Path

# Add server to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.core.derive_steps import derive_steps


REGISTER = {"id": "register", "label": "Register repo", "done": False}
PIPELINE = {"id": "pipeline", "label": "Create pipeline folder", "done": False}


class TestDeriveSteps(unittest.TestCase):

    def test_folder_exists_unregistered_no_pipeline_returns_both_steps_in_order(self):
        steps = derive_steps(folderExists=True, registered=False, hasPipelineFolder=False)
        self.assertEqual(steps, [REGISTER, PIPELINE])

    def test_complete_returns_no_steps(self):
        self.assertEqual(derive_steps(folderExists=True, registered=True, hasPipelineFolder=True), [])

    def test_registered_without_pipeline_returns_pipeline_only(self):
        self.assertEqual(derive_steps(folderExists=True, registered=True, hasPipelineFolder=False), [PIPELINE])

    def test_unregistered_with_pipeline_returns_register_only(self):
        self.assertEqual(derive_steps(folderExists=True, registered=False, hasPipelineFolder=True), [REGISTER])

    def test_folder_missing_does_not_gate_output(self):
        steps = derive_steps(folderExists=False, registered=False, hasPipelineFolder=False)
        self.assertEqual(steps, [REGISTER, PIPELINE])

    def test_each_item_has_exactly_id_label_done_and_order_is_stable(self):
        first = derive_steps(folderExists=True, registered=False, hasPipelineFolder=False)
        second = derive_steps(folderExists=True, registered=False, hasPipelineFolder=False)
        self.assertEqual(first, second)
        for step in first:
            self.assertEqual(set(step.keys()), {"id", "label", "done"})


if __name__ == "__main__":
    unittest.main()
