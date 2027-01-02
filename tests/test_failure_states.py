"""P-4 at design time: a new checklist item carries a 'Failure states:' line in the response-map format; an item without it
is refused with a grill question; with it the item is applied and the line stays in the body. Plain unittest; the route
tests are skipped where flask is not installed. Nothing here reaches a model or a service."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist as cl, failure_states as fs, grill, store

try:
    from server import app as appmod
except ImportError:
    appmod = None

LINE = "Failure states: stage blocked -> the overseer parks it and files a fix task by the next tick; save refused -> the page shows the reason by the same request"
NONE_LINE = "Failure states: none (a documentation edit with no runtime path)"
FIXTURE = "# Checklist: Fixture\n\n- [ ] FF-1 First <!-- deps: -->\n  Old body.\n"


class ParseTests(unittest.TestCase):
    def test_a_valid_line_gives_each_state_responder_and_deadline(self):
        got = fs.parse(["What it does.", LINE])
        self.assertEqual(got["problems"], [])
        self.assertEqual([s["state"] for s in got["states"]], ["stage blocked", "save refused"])
        self.assertEqual(got["states"][0]["responder"], "the overseer parks it and files a fix task")
        self.assertEqual(got["states"][0]["deadline"], "the next tick")

    def test_none_needs_a_reason(self):
        self.assertEqual(fs.problems(NONE_LINE), [])
        self.assertTrue(fs.parse(NONE_LINE)["none"])
        self.assertTrue(fs.problems("Failure states: none"))
        self.assertTrue(fs.problems("Failure states: none ()"))

    def test_none_with_trailing_text_after_bracket_is_accepted(self):
        """Sighting 2026-12-13: 'Failure states: none (reason). ACCEPTANCE: ...' must not be blocked."""
        got = fs.parse("Failure states: none (repo setup; a failed push check blocks the push and names the file). ACCEPTANCE: it is present")
        self.assertEqual(got["none"], True)
        self.assertEqual(got["reason"], "repo setup; a failed push check blocks the push and names the file")
        self.assertEqual(got["problems"], [])

    def test_none_with_trailing_full_stop_only_is_accepted(self):
        """Sighting 2026-12-14: 'Failure states: none (reason).' must not be blocked."""
        got = fs.parse("Failure states: none (a skill file; a failed save leaves the previous version).")
        self.assertEqual(got["none"], True)
        self.assertEqual(got["reason"], "a skill file; a failed save leaves the previous version")
        self.assertEqual(got["problems"], [])

    def test_none_with_clean_shape_still_works(self):
        """Existing shape without trailing text must still parse."""
        got = fs.parse("Failure states: none (a documentation edit with no runtime path)")
        self.assertEqual(got["none"], True)
        self.assertEqual(got["reason"], "a documentation edit with no runtime path")
        self.assertEqual(got["problems"], [])

    def test_a_missing_empty_or_malformed_line_is_a_problem(self):
        self.assertEqual(fs.problems("just a body"), ["no Failure states line"])
        self.assertTrue(fs.problems("Failure states:"))
        self.assertTrue(fs.problems("Failure states: it might fail"))
        self.assertTrue(fs.problems("Failure states: it fails -> someone looks"))     # no deadline
        self.assertTrue(fs.problems("Failure states: ; ;"))                           # semicolons only: no state named
        self.assertTrue(fs.problems("Failure states: a -> b by c; broken entry"))     # one bad entry spoils the line

    def test_the_question_names_the_item_the_format_and_p4(self):
        q = fs.question("Sweep filer", "no line here")
        self.assertIn("Sweep filer", q)
        self.assertIn("P-4", q)
        self.assertIn("<state> -> ", q)
        self.assertEqual(fs.question("Sweep filer", LINE), "")


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Fixture", "x", self.root)
        store.write_file(self.slug, "checklist.md", FIXTURE, self.root)

    def text(self):
        return store.read_file(self.slug, "checklist.md", self.root)


class ChecklistDiffTests(Gate):
    def test_an_added_item_without_the_line_is_refused_with_a_question_and_nothing_is_written(self):
        proposal = {"ops": [{"op": "add", "title": "Sweep filer", "body": "Files findings."}]}
        res = cl.preview(self.slug, proposal, self.root)
        self.assertFalse(res[0]["ok"])
        self.assertIn("Failure states", res[0]["question"])
        self.assertEqual(res[0]["summary"], res[0]["question"])
        with self.assertRaises(cl.ChecklistError) as ctx:
            cl.apply(self.slug, proposal, root=self.root)
        self.assertIn("Sweep filer", str(ctx.exception))
        self.assertEqual(self.text(), FIXTURE)

    def test_an_added_item_with_the_line_is_applied_and_the_line_is_kept_in_the_body(self):
        proposal = {"ops": [{"op": "add", "title": "Sweep filer", "body": "Files findings.\n" + LINE}]}
        res = cl.preview(self.slug, proposal, self.root)
        self.assertTrue(res[0]["ok"])
        cl.apply(self.slug, proposal, root=self.root)
        item = cl.items(cl.parse(self.text()))[-1]
        self.assertIn(LINE, cl.plain_body(item))
        self.assertEqual(fs.problems(cl.plain_body(item)), [])

    def test_none_with_a_reason_is_allowed_and_none_without_one_is_not(self):
        ok = {"ops": [{"op": "add", "title": "Docs", "body": NONE_LINE}]}
        self.assertTrue(cl.preview(self.slug, ok, self.root)[0]["ok"])
        bad = {"ops": [{"op": "add", "title": "Docs", "body": "Failure states: none"}]}
        self.assertFalse(cl.preview(self.slug, bad, self.root)[0]["ok"])

    def test_every_part_of_a_split_needs_the_line(self):
        parts = [{"title": "Part one", "body": LINE}, {"title": "Part two", "body": "no line"}]
        res = cl.preview(self.slug, {"ops": [{"op": "split", "id": "FF-1", "into": parts}]}, self.root)
        self.assertFalse(res[0]["ok"])
        self.assertIn("Part two", res[0]["question"])
        parts[1]["body"] = NONE_LINE
        self.assertTrue(cl.preview(self.slug, {"ops": [{"op": "split", "id": "FF-1", "into": parts}]}, self.root)[0]["ok"])

    def test_a_change_to_an_existing_item_is_not_asked(self):
        res = cl.preview(self.slug, {"ops": [{"op": "change", "id": "FF-1", "title": "First, reworded"}]}, self.root)
        self.assertTrue(res[0]["ok"])

    def test_one_refused_op_does_not_stop_the_selected_good_one(self):
        proposal = {"ops": [{"op": "add", "title": "No line", "body": "x"}, {"op": "add", "title": "Has line", "body": LINE}]}
        res = cl.preview(self.slug, proposal, self.root)
        self.assertEqual([r["ok"] for r in res], [False, True])
        cl.apply(self.slug, proposal, only=[1], root=self.root)
        self.assertEqual([i["title"] for i in cl.items(cl.parse(self.text()))], ["First", "Has line"])


class CurrentFormTests(unittest.TestCase):
    NEW = "Failure states: a stage fails -> caught by the overseer tick, goes to the pipeline owner by the next tick"
    OLD = "Failure states: stage blocked -> the overseer parks it and files a fix task by the next tick"
    NONE = "Failure states: none (a documentation edit with no runtime path)"

    def test_new_example_line_has_no_problems_and_no_hint(self):
        self.assertEqual(fs.problems(self.NEW), [])
        self.assertEqual(fs.parse(self.NEW)["hint"], "")

    def test_grill_question_names_caught_by_and_goes_to(self):
        q = fs.question("Sweep filer", "no line here")
        self.assertIn("caught by", q)
        self.assertIn("goes to", q)

    def test_an_old_valid_line_still_parses_and_gets_a_hint_not_a_problem(self):
        got = fs.parse(self.OLD)
        self.assertEqual(got["problems"], [])
        self.assertEqual(len(got["states"]), 1)
        self.assertIn("caught by", got["hint"])
        self.assertEqual(fs.lint(self.OLD), [])

    def test_none_with_a_reason_still_passes(self):
        got = fs.parse(self.NONE)
        self.assertEqual(got["problems"], [])
        self.assertTrue(got["none"])
        self.assertEqual(got["hint"], "")


class ProtocolTests(unittest.TestCase):
    def test_the_seed_and_the_protocol_tell_the_grill_to_ask_for_failure_states(self):
        self.assertIn("failure states", grill.FAILURE_STATES_RULE)
        self.assertIn(fs.FORMAT, grill.FAILURE_STATES_RULE)
        proto = grill.PROTOCOL_PATH.read_text(encoding="utf-8")
        self.assertIn("Failure states (P-4)", proto)
        self.assertIn("Failure states:", proto)


@unittest.skipIf(appmod is None, "flask and markdown are not installed")
class RouteTests(Gate):
    def setUp(self):
        super().setUp()
        self.client = appmod.create_app(self.root).test_client()

    def test_the_apply_route_refuses_an_item_without_the_line_and_accepts_one_with_it(self):
        bad = self.client.post(f"/api/features/{self.slug}/checklist/apply", json={"proposal": {"ops": [{"op": "add", "title": "T", "body": "b"}]}})
        self.assertGreaterEqual(bad.status_code, 400)
        self.assertEqual(self.text(), FIXTURE)
        good = self.client.post(f"/api/features/{self.slug}/checklist/apply", json={"proposal": {"ops": [{"op": "add", "title": "T", "body": LINE}]}})
        self.assertEqual(good.status_code, 200, good.get_data(as_text=True))
        self.assertIn(LINE, self.text())

    def test_the_checklist_lint_flags_an_unfiled_item_without_the_line_and_not_one_with_it(self):
        store.write_file(self.slug, "checklist.md", FIXTURE + f"- [ ] FF-2 Second <!-- deps: -->\n  {LINE}\n"
                         "- [x] FF-3 Done one <!-- deps: -->\n", self.root)
        rows = {r["id"]: r for r in self.client.get(f"/api/features/{self.slug}/checklist").get_json()}
        self.assertEqual(rows["FF-1"]["failureLint"], ["no Failure states line"])
        self.assertEqual(rows["FF-2"]["failureLint"], [])
        self.assertEqual(rows["FF-3"]["failureLint"], [])


if __name__ == "__main__":
    unittest.main()
