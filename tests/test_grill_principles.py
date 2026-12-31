"""The Grill seed carries the owner's principles index and the principles file as a read-only root (FF-1).
Plain unittest, standard library only. The chat plugin and the model choice are stand-ins: nothing here reaches a model."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill, principles, store

INDEX = ("P-1: Triggers over polls. React to events; do not run timers that check whether something changed.\n"
         "P-4: Every failure state has a response. Name who responds, and by when.\n")
SKILL = ("## The principles\n\n"
         "**P-1 Triggers over polls.** React to events; do not run timers.\n"
         "Longer paragraph.\n- Plan question: what event starts this work?\n\n"
         "**P-2 Prefer Rust.** New code prefers Rust.\n- Why: owner.\n")


class FakeChat:
    def __init__(self):
        self.calls = []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data.decode()) if req.data else None
        path = "/" + req.full_url.split("://", 1)[1].split("/", 1)[1]
        self.calls.append((req.get_method(), path, body))
        if path == "/api/chat/new":
            return io.BytesIO(json.dumps({"id": "chat-1-abc"}).encode())
        if path.endswith("/message"):
            return io.BytesIO(b'data: {"type": "chunk", "text": "Q1"}\n\ndata: {"type": "done"}\n\n')
        if req.get_method() == "GET":
            return io.BytesIO(json.dumps({"transcript": []}).encode())
        return io.BytesIO(b"{}")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.root.mkdir()
        self.proto = self.tmp / "protocol.md"
        self.proto.write_text("PROTOCOL TEXT", encoding="utf-8")
        self.index = self.tmp / "state" / "index.md"
        self.skilldir = self.tmp / "skills" / "principles"
        self.skilldir.mkdir(parents=True)
        self.skill = self.skilldir / "SKILL.md"
        self.fake = FakeChat()
        for target, name, value in ((grill, "_urlopen", self.fake),
                                    (principles, "index_path", lambda: self.index),
                                    (principles, "skill_path", lambda: self.skill)):
            saved = getattr(target, name)
            setattr(target, name, value)
            self.addCleanup(setattr, target, name, saved)
        for fn, val in (("gather", {}), ("choose", {"provider": "local", "model": "m", "reason": "stub"})):
            p = mock.patch.object(grill.grill_model, fn, return_value=val)
            p.start()
            self.addCleanup(p.stop)

    def seed(self, request="build a thing", **kw):
        slug = store.create_feature("Thing", request, self.root)
        return slug, grill.build_seed(slug, self.root, self.tmp / "norepos", self.proto, **kw)


class LoaderTests(Base):
    def test_the_shared_index_is_used_when_it_is_there(self):
        self.index.parent.mkdir(parents=True)
        self.index.write_text(INDEX, encoding="utf-8")
        self.skill.write_text(SKILL, encoding="utf-8")
        got = principles.load_principles()
        self.assertEqual((got["source"], got["error"], got["file"]), ("index", "", str(self.skill)))
        self.assertEqual([p["id"] for p in got["principles"]], ["P-1", "P-4"])

    def test_without_the_index_the_same_lines_are_built_from_the_skill_file(self):
        self.skill.write_text(SKILL, encoding="utf-8")
        got = principles.load_principles()
        self.assertEqual(got["source"], "skill")
        self.assertEqual([p["id"] for p in got["principles"]], ["P-1", "P-2"])
        self.assertIn("Plan question: what event starts this work?", got["text"])

    def test_a_repeated_id_keeps_its_first_line(self):
        got = principles.parse_index("P-1: first\nP-2: other\nP-1: second\nnot a rule\n")
        self.assertEqual(got, [{"id": "P-1", "text": "first"}, {"id": "P-2", "text": "other"}])

    def test_neither_source_is_an_error_naming_both_paths(self):
        got = principles.load_principles()
        self.assertEqual((got["source"], got["principles"], got["file"]), ("none", [], ""))
        self.assertIn(str(self.index), got["error"])
        self.assertIn(str(self.skill), got["error"])


class LoaderGuardTests(Base):
    def test_an_empty_index_file_falls_back_to_the_skill_file(self):
        self.index.parent.mkdir(parents=True)
        self.index.write_text('', encoding='utf-8')
        self.skill.write_text(SKILL, encoding='utf-8')
        got = principles.load_principles()
        self.assertEqual((got['source'], got['file']), ('skill', str(self.skill)))
        self.assertEqual([p['id'] for p in got['principles']], ['P-1', 'P-2'])

    def test_the_index_alone_is_used_and_names_no_file(self):
        self.index.parent.mkdir(parents=True)
        self.index.write_text(INDEX, encoding='utf-8')
        got = principles.load_principles()
        self.assertEqual((got['source'], got['file'], got['error']), ('index', '', ''))
        self.assertEqual(got['text'], 'P-1: Triggers over polls. React to events; do not run timers that check whether something changed.\nP-4: Every failure state has a response. Name who responds, and by when.')

    def test_each_index_entry_keeps_its_id_and_the_rest_of_its_line(self):
        self.index.parent.mkdir(parents=True)
        self.index.write_text(INDEX, encoding='utf-8')
        got = principles.load_principles()
        self.assertEqual(got['principles'][1], {'id': 'P-4', 'text': 'Every failure state has a response. Name who responds, and by when.'})

    def test_a_directory_where_the_index_should_be_is_not_an_error(self):
        self.index.mkdir(parents=True)
        self.skill.write_text(SKILL, encoding='utf-8')
        got = principles.load_principles()
        self.assertEqual((got['source'], got['error']), ('skill', ''))

    def test_the_skill_built_text_puts_title_rule_and_question_on_one_line(self):
        self.skill.write_text(SKILL, encoding='utf-8')
        got = principles.load_principles()
        self.assertEqual(got['text'].splitlines()[0], 'P-1: Triggers over polls. React to events; do not run timers.  Plan question: what event starts this work?')

    def test_a_second_plan_question_under_one_principle_is_ignored(self):
        text = '## P-5 Ask first\nRule here.\n- Plan question: first?\n- Plan question: second?\n'
        self.assertEqual(principles.index_from_skill(text), 'P-5: Ask first Rule here.  Plan question: first?')

    def test_an_indented_index_line_is_still_a_principle(self):
        self.assertEqual(principles.parse_index('   P-7: indented rule  \n'), [{'id': 'P-7', 'text': 'indented rule'}])

    def test_a_line_that_does_not_start_with_the_id_and_colon_is_skipped(self):
        self.assertEqual(principles.parse_index('P-1 no colon\nx P-2: not at start\n'), [])


class NewHeadingTests(unittest.TestCase):
    NEW = ("## P-1 Triggers over polls\n"
           "React to events; do not run timers.\n"
           "- Plan question: what event starts this work?\n\n"
           "## P-2 Prefer Rust\n"
           "New code prefers Rust.\n")

    def test_new_form_gives_title_rule_and_question_per_principle(self):
        self.assertEqual(principles.index_from_skill(self.NEW),
                         "P-1: Triggers over polls React to events; do not run timers.  Plan question: what event starts this work?\n"
                         "P-2: Prefer Rust New code prefers Rust.")

    def test_new_form_heading_with_no_rule_line_gives_empty_rule(self):
        got = principles.index_from_skill("## P-3 Only a title\n- Plan question: what next?\n")
        self.assertIn("P-3: Only a title", got)
        self.assertIn("Plan question: what next?", got)
        self.assertNotIn("- Plan", got)

    def test_a_page_with_no_principles_in_either_form_gives_none(self):
        self.assertEqual(principles.index_from_skill("# Notes\nNo rules here.\n"), "")
        with tempfile.TemporaryDirectory() as d:
            skill = Path(d) / "SKILL.md"
            skill.write_text("# Notes\nNo rules here.\n", encoding="utf-8")
            got = principles.load_principles(index=Path(d) / "missing.md", skill=skill)
        self.assertEqual(got["source"], "none")
        self.assertIn("no P-n rules", got["error"])


class SeedTests(Base):
    def setUp(self):
        super().setUp()
        self.index.parent.mkdir(parents=True)
        self.index.write_text(INDEX, encoding="utf-8")
        self.skill.write_text(SKILL, encoding="utf-8")

    def test_the_seed_carries_the_index_and_names_the_file_within_the_context_cap(self):
        _, (seed, stats) = self.seed()
        self.assertIn("P-4: Every failure state has a response.", seed)
        self.assertIn(f"`{self.skill}`", seed)
        self.assertIn("cite the P-number", seed)
        self.assertIn("PROPOSED PRINCIPLE", seed)
        self.assertLess(seed.index("P-4: Every failure"), seed.index("feature file `request.md`"))
        self.assertLess(len(seed), grill.CONTEXT_CAP)
        self.assertEqual((stats["principles_source"], stats["principles_count"], stats["principles_warning"]),
                         ("index", 2, ""))
        self.assertEqual(stats["principles_file"], str(self.skill))

    def test_the_index_survives_a_request_that_fills_the_context(self):
        _, (seed, _) = self.seed(request="x" * (grill.CONTEXT_CAP * 2))
        self.assertIn("P-1: Triggers over polls.", seed)

    def test_an_event_versus_timer_item_seed_contains_p_1(self):
        slug = store.create_feature("Watcher", "Decide: poll the queue every minute or wake on a task event?", self.root)
        seed, _ = grill.build_seed(slug, self.root, self.tmp / "norepos", self.proto)
        self.assertIn("P-1", seed)
        self.assertIn("Triggers over polls", seed)

    def test_a_missing_index_and_skill_adds_a_visible_warning_to_the_stats_and_the_seed(self):
        self.index.unlink()
        self.skill.unlink()
        _, (seed, stats) = self.seed()
        self.assertIn(str(self.index), stats["principles_warning"])
        self.assertEqual((stats["principles_count"], stats["principles_source"]), (0, "none"))
        self.assertIn("WARNING: Principles index missing", seed)

    def test_start_adds_the_principles_folder_as_a_read_only_root(self):
        slug = store.create_feature("Thing", "build a thing", self.root)
        grill.start(slug, root=self.root, repos=self.tmp / "norepos")
        body = self.fake.calls[0][2]
        self.assertIn({"path": str(self.skilldir), "readOnly": True, "name": "principles"}, body["siblingRoots"])
        self.assertTrue(body["readOnly"])

    def test_start_without_the_file_adds_no_root(self):
        self.skill.unlink()
        slug = store.create_feature("Thing", "build a thing", self.root)
        grill.start(slug, root=self.root, repos=self.tmp / "norepos")
        self.assertNotIn("siblingRoots", self.fake.calls[0][2])

    def frames(self, title):
        slug = store.create_feature(title, "build a thing", self.root)
        meta = grill.start(slug, root=self.root, repos=self.tmp / "norepos")
        with mock.patch.object(grill, "PROTOCOL_PATH", self.proto):
            lines = grill.stream_turn(slug, meta["id"], None, self.root, self.tmp / "norepos")
            return [json.loads(ln[len("data:"):]) for ln in lines if ln.startswith("data:")]

    def test_the_first_turn_streams_a_principles_warning_only_when_none_are_loaded(self):
        self.assertNotIn("principles-warning", [f["type"] for f in self.frames("First")])
        self.index.unlink()
        self.skill.unlink()
        warn = [f for f in self.frames("Second") if f["type"] == "principles-warning"]
        self.assertEqual(len(warn), 1)
        self.assertIn("Principles index missing", warn[0]["message"])


if __name__ == "__main__":
    unittest.main()
