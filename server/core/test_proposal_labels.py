import tempfile
import unittest
from pathlib import Path

from server.core import checklist, failure_states, proposal_labels, store

ONE_LINE = ("Adds the thing. Failure states: refused save -> the page shows the reason by the next click; model timeout -> the grill says so by the next turn. "
            "Trigger: the owner presses Apply. ACCEPTANCE: a test passes. P-5: the 375 px page wraps it. Milestone 1: in")


class NormaliseTests(unittest.TestCase):
    def test_mid_line_labels_each_start_a_line(self):
        out = proposal_labels.normalise(ONE_LINE).split("\n")
        self.assertEqual([l.split(":")[0] for l in out], ["Adds the thing.", "Failure states", "Trigger", "ACCEPTANCE", "P-5", "Milestone 1"])

    def test_no_word_changes(self):
        self.assertEqual(proposal_labels.normalise(ONE_LINE).split(), ONE_LINE.split())

    def test_labels_already_at_line_start_come_back_identical(self):
        body = "Why\nFailure states: a -> b by c\nTrigger: x\nACCEPTANCE: y\nMilestone 1: in"
        self.assertEqual(proposal_labels.normalise(body), body)

    def test_a_word_that_only_looks_like_a_label_is_left_alone(self):
        for body in ("see ACCEPTANCEX: x", "notrigger: y and Trigger:glued", "text P-x: y", "glued.Trigger: y", "end of line ACCEPTANCE"):
            self.assertEqual(proposal_labels.normalise(body), body)

    def test_failure_states_label_is_found_in_any_case(self):
        self.assertEqual(proposal_labels.normalise("Because. failure states: a -> b by c"), "Because.\nfailure states: a -> b by c")


class AppliedItemTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.slug = store.create_feature("Demo feature", "req", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist\n\n", self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_preview_passes_and_the_applied_item_has_each_label_on_its_own_line(self):
        proposal = {"ops": [{"op": "add", "title": "Mid-line labels", "body": ONE_LINE}]}
        results = checklist.preview(self.slug, proposal, self.root)
        self.assertTrue(results[0]["ok"], results)
        checklist.apply(self.slug, proposal, root=self.root)
        item = checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))[0]
        starts = [l.strip().split(":")[0] for l in item["body"] if l.strip()]
        self.assertEqual(starts, ["Adds the thing.", "Failure states", "Trigger", "ACCEPTANCE", "P-5", "Milestone 1"])
        self.assertEqual(failure_states.problems(checklist.plain_body(item)), [])

    def test_the_same_body_is_refused_without_the_normaliser(self):
        from unittest import mock
        with mock.patch.object(proposal_labels, "normalise", lambda b: b):
            results = checklist.preview(self.slug, {"ops": [{"op": "add", "title": "Mid-line labels", "body": ONE_LINE}]}, self.root)
        self.assertFalse(results[0]["ok"])


if __name__ == "__main__":
    unittest.main()
