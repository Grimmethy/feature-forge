"""The milestone is a first-class field on a checklist item: a 'milestone: <n>:<in|later|out>' key in its comment.
Plain unittest, standard library only. An item with only the old 'Milestone <n>: later' body line keeps working."""
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist as cl, file_next, store

FILED = "2026-12-01"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Fixture", "x", self.root)
        store.write_file(self.slug, "request.md", "repo: alpha\nx\n", self.root)

    def write(self, body):
        store.write_file(self.slug, "checklist.md", "# Checklist: Fixture\n\n" + body, self.root)

    def text(self):
        return store.read_file(self.slug, "checklist.md", self.root)

    def item(self, item_id):
        return next(i for i in cl.items(cl.parse(self.text())) if i["id"] == item_id)


class Read(Base):
    def test_the_field_is_parsed_and_the_old_body_line_is_still_read(self):
        self.write("- [ ] FF-1 A <!-- milestone: 2:later -->\n- [ ] FF-2 B <!-- -->\n  Milestone 3: out\n- [ ] FF-3 C <!-- -->\n  Milestone 1: in\n- [ ] FF-4 D <!-- -->\n")
        got = [cl.milestone(self.item(f"FF-{n}")) for n in (1, 2, 3, 4)]
        self.assertEqual(got, [{"n": 2, "state": "later", "source": "meta"}, {"n": 3, "state": "out", "source": "body"},
                               {"n": 1, "state": "in", "source": "body"}, None])

    def test_the_field_holds_an_item_with_no_body_line_and_wins_over_the_body(self):
        self.write("- [ ] FF-1 A <!-- milestone: 2:later -->\n- [ ] FF-2 B <!-- milestone: 2:in -->\n  Milestone 2: later\n")
        self.assertTrue(cl.is_held(self.item("FF-1")))
        self.assertEqual(cl.held_line(self.item("FF-1")), "Milestone 2: later")
        self.assertFalse(cl.is_held(self.item("FF-2")), "the field says in, the stale body line does not hold it")
        self.assertEqual(cl.held_line(self.item("FF-2")), "")

    def test_a_held_item_by_field_is_not_fed_and_its_dependant_waits(self):
        self.write(f"- [ ] FF-1 A <!-- milestone: 2:out -->\n- [ ] FF-2 B <!-- deps: FF-1 -->\n- [ ] FF-3 C <!-- -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-3")
        self.write(f"- [ ] FF-1 A <!-- milestone: 2:out -->\n- [ ] FF-2 B <!-- deps: FF-1 -->\n- [ ] FF-3 C <!-- task: t filed: {FILED} -->\n")
        self.assertIsNone(file_next.next_unit(self.slug, self.root))

    def test_numbers_have_no_cap(self):
        self.write("- [ ] FF-1 A <!-- milestone: 4096:later -->\n")
        self.assertEqual(cl.milestone(self.item("FF-1"))["n"], 4096)

    def test_the_field_is_in_the_checklist_listing(self):
        self.write("- [ ] FF-1 A <!-- milestone: 2:later -->\n- [ ] FF-2 B <!-- -->\n")
        rows = {r["id"]: r for r in self._client().get(f"/api/features/{self.slug}/checklist").get_json()}
        self.assertEqual(rows["FF-1"]["milestone"], {"n": 2, "state": "later", "source": "meta"})
        self.assertTrue(rows["FF-1"]["held"])
        self.assertIsNone(rows["FF-2"]["milestone"])

    def _client(self):
        from server import app as appmod
        return appmod.create_app(self.root).test_client()


class Write(Base):
    def setUp(self):
        super().setUp()
        gate = mock.patch.object(cl, "_require_failure_states", lambda before, after: None)    # the P-4 line has its own tests
        gate.start()
        self.addCleanup(gate.stop)

    def test_add_and_change_ops_write_the_field(self):
        self.write("- [ ] FF-1 A <!-- -->\n")
        prop = {"ops": [{"op": "add", "title": "New one", "milestone": "2:later"},
                        {"op": "change", "id": "FF-1", "milestone": {"n": 1, "state": "in"}}]}
        res = cl.apply(self.slug, prop, root=self.root)["results"]
        self.assertTrue(all(r["ok"] for r in res), res)
        self.assertEqual(self.item("FF-1")["meta"]["milestone"], "1:in")
        self.assertEqual(self.item("FF-2")["meta"]["milestone"], "2:later")
        self.assertIn("milestone: 2:later", self.text())

    def test_change_with_empty_milestone_clears_it_and_a_bad_value_is_refused(self):
        self.write("- [ ] FF-1 A <!-- milestone: 2:later -->\n")
        cl.apply(self.slug, {"ops": [{"op": "change", "id": "FF-1", "milestone": ""}]}, root=self.root)
        self.assertNotIn("milestone", self.item("FF-1")["meta"])
        before = self.text()
        for bad in ("soon", "x:later", "2:never", 7.5):
            with self.assertRaises(cl.ChecklistError, msg=str(bad)):
                cl.apply(self.slug, {"ops": [{"op": "change", "id": "FF-1", "milestone": bad}]}, root=self.root)
        self.assertEqual(self.text(), before)

    def test_a_split_part_inherits_the_milestone(self):
        self.write("- [ ] FF-1 A <!-- milestone: 3:later -->\n")
        cl.apply(self.slug, {"ops": [{"op": "split", "id": "FF-1", "into": [{"title": "Part one"}, {"title": "Part two"}]}]}, root=self.root)
        self.assertEqual([self.item(i)["meta"].get("milestone") for i in ("FF-2", "FF-3")], ["3:later", "3:later"])

    def test_add_item_takes_a_milestone(self):
        new = cl.add_item(self.slug, "Late", "", milestone="2:later", root=self.root)
        self.assertEqual(self.item(new)["meta"]["milestone"], "2:later")
        with self.assertRaises(ValueError):
            cl.add_item(self.slug, "Bad", "", milestone="nope", root=self.root)

    def test_release_turns_the_field_to_in_and_the_item_is_fed(self):
        self.write("- [ ] FF-1 A <!-- milestone: 2:later -->\n  Milestone 2: later\n- [ ] FF-2 B <!-- milestone: 2:out -->\n")
        self.assertIsNone(file_next.next_unit(self.slug, self.root))
        r = cl.release_item(self.slug, "FF-1", self.root)
        self.assertEqual(r["lines"], ["Milestone 2: in", "Milestone 2: in"])
        self.assertEqual(self.item("FF-1")["meta"]["milestone"], "2:in")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-1")
        self.assertIn("2:out", self.text(), "the other item is untouched")


if __name__ == "__main__":
    unittest.main()
