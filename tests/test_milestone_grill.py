"""The Grill sets the milestone through the 'milestone' key of its add and change ops, and the protocol tells the model so.
Plain unittest, standard library only."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist as cl, grill, store

DOC = (Path(__file__).resolve().parents[1] / "Docs" / "GRILL_PROTOCOL.md").read_text(encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Fixture", "x", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist: Fixture\n\n- [ ] FF-1 One <!-- milestone: 2:later -->\n  Some text\n- [ ] FF-2 Two <!-- -->\n", self.root)
        gate = mock.patch.object(cl, "_require_failure_states", lambda before, after: None)
        gate.start()
        self.addCleanup(gate.stop)

    def item(self, item_id):
        return next(i for i in cl.items(cl.parse(store.read_file(self.slug, "checklist.md", self.root))) if i["id"] == item_id)


class GrillMilestone(Base):
    def test_a_grill_proposal_block_with_milestone_keys_previews_and_applies(self):
        reply = ('Agreed.\n```checklist-diff\n{"ops": [{"op": "add", "title": "Later thing", "milestone": "3:later"},'
                 ' {"op": "change", "id": "FF-2", "milestone": "1:in"}, {"op": "change", "id": "FF-1", "milestone": ""}]}\n```')
        proposal, _repaired, err = grill._parse_proposal_block(grill.PROPOSAL_RE.search(reply).group(1))
        self.assertIsNone(err)
        res = cl.preview(self.slug, proposal, self.root)
        self.assertEqual([r["ok"] for r in res], [True, True, True], res)
        self.assertNotIn("ignored unknown", " ".join(r["summary"] for r in res), "the key is known to the ops, not ignored")
        self.assertIn("milestone 3:later", res[0]["summary"])
        self.assertIn("milestone 1:in", res[1]["summary"])
        self.assertIn("milestone cleared", res[2]["summary"])
        cl.apply(self.slug, proposal, root=self.root)
        self.assertEqual(self.item("FF-3")["meta"]["milestone"], "3:later")
        self.assertEqual(self.item("FF-2")["meta"]["milestone"], "1:in")
        self.assertNotIn("milestone", self.item("FF-1")["meta"])

    def test_the_item_grill_seed_shows_the_milestone(self):
        self.assertIn("Milestone: 2:later.", grill.item_section(self.slug, "FF-1", self.root))
        self.assertIn("Milestone: none set.", grill.item_section(self.slug, "FF-2", self.root))

    def test_the_protocol_names_the_key_its_values_and_forbids_the_body_line(self):
        self.assertIn('"milestone": "2:later"', DOC)
        self.assertIn("`milestone` key on an `add` or `change` op", DOC)
        self.assertIn('`"<n>:in"`', DOC)
        self.assertIn("Never write a `Milestone <n>: in` line in the body", DOC)


if __name__ == "__main__":
    unittest.main()
