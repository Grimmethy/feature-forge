"""Tests for item grills and checklist-diff proposals in server/core/grill.py: the item seed, node validation, extracting the
newest proposal from a conversation, and the protocol text. Plain unittest, standard library only; the chat plugin is a fake."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill, store

CHECKLIST = """# Checklist: Thing

- [x] FF-1 Scaffold <!-- task: adhoc-1 premium: true deps: filed: 2026-11-13 manual: true -->
- [ ] FF-2 Build the core <!-- premium: true deps: FF-1 -->
  Write server/core/core.py with tests.
  Acceptance: tests pass.
- [ ] FF-3 Wire the routes <!-- deps: FF-2 -->
"""
BLOCK = '```checklist-diff\n{"ops": [{"op": "add", "title": "Docs"}]}\n```'


class FakeChat:
    def __init__(self, transcript=None):
        self.calls, self.transcript = [], transcript or []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data.decode()) if req.data else None
        path = "/" + req.full_url.split("://", 1)[1].split("/", 1)[1]
        self.calls.append((req.get_method(), path, body))
        if path == "/api/chat/new":
            return io.BytesIO(json.dumps({"id": "chat-1-abc"}).encode())
        if req.get_method() == "GET":
            return io.BytesIO(json.dumps({"transcript": self.transcript}).encode())
        return io.BytesIO(b"{}")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Thing", "build a thing", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)
        self.proto = Path(tmp.name) / "p.md"
        self.proto.write_text("PROTOCOL", encoding="utf-8")
        self.fake = FakeChat()
        saved = grill._urlopen
        grill._urlopen = self.fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", saved))


class ItemSeedTests(Base):
    def seed(self, node):
        return grill.build_seed(self.slug, self.root, Path(self.root) / "norepos", self.proto, node=node)[0]

    def test_an_item_seed_carries_the_item_its_neighbours_and_the_job(self):
        seed = self.seed("FF-2")
        self.assertIn("checklist item FF-2: Build the core", seed)
        self.assertIn("It waits for: FF-1. Waiting for it: FF-3.", seed)
        self.assertIn("Write server/core/core.py with tests.", seed)
        self.assertIn("propose splitting it into smaller tasks", seed)
        self.assertIn("Filed: no", seed)

    def test_a_filed_item_is_described_as_locked(self):
        self.assertIn("locked", self.seed("FF-1"))

    def test_the_feature_seed_has_no_item_section(self):
        self.assertNotIn("This session is about checklist item", self.seed("feature"))

    def test_an_unknown_item_is_refused(self):
        with self.assertRaisesRegex(grill.GrillError, "no such item FF-9"):
            self.seed("FF-9")


class StartAndStreamTests(Base):
    def test_start_refuses_an_unknown_item_before_any_chat_call(self):
        with self.assertRaisesRegex(grill.GrillError, "no such item"):
            grill.start(self.slug, "FF-9", root=self.root)
        self.assertEqual(self.fake.calls, [])

    def test_start_records_the_item_node(self):
        self.assertEqual(grill.start(self.slug, "FF-3", root=self.root)["node"], "FF-3")

    def test_the_first_turn_of_an_item_session_sends_the_item_seed(self):
        grill.start(self.slug, "FF-2", root=self.root)
        sent = []
        def fake_open(req, timeout=None):
            if req.data is None:                  # a GET (the session's transcript): nothing to record
                return io.BytesIO(json.dumps({"transcript": []}).encode())
            sent.append(json.loads(req.data.decode()))
            return io.BytesIO(b"data: {}\n\n")
        grill._urlopen = fake_open
        list(grill.stream_turn(self.slug, "chat-1-abc", None, self.root, Path(self.root) / "norepos"))
        self.assertIn("checklist item FF-2", sent[0]["message"])


class DependencyErrorTests(unittest.TestCase):
    """Tests for dependency validation errors in grill_proposal endpoint."""

    def test_bad_dependency_returns_400_with_json_error(self):
        """A proposal with deps=['FF-1b'] returns 400 and names the bad dep."""
        from server.app import create_app
        from server.core import grill, store

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        slug = store.create_feature("Thing", "build a thing", root)
        store.write_file(slug, "checklist.md", CHECKLIST, root)
        fake = FakeChat()
        saved = grill._urlopen
        grill._urlopen = fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", saved))

        app = create_app(root=root)
        client = app.test_client()

        grill.start(slug, "FF-2", root=root)
        fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Docs", "deps": ["FF-1b"]}]}\n```'},
        ]
        resp = client.post(f"/api/grill/{slug}/chat-1-abc/proposal")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content_type, "application/json")
        body = resp.get_json()
        self.assertIn("error", body)
        self.assertIn("FF-1b", body["error"])
        self.assertIn("dependencies must be whole items like FF-1", body["error"])


class ProposalTests(Base):
    def test_extract_the_only_block(self):
        self.assertEqual(grill.extract_proposal("here you go\n" + BLOCK), {"ops": [{"op": "add", "title": "Docs"}]})

    def test_the_last_block_wins(self):
        newer = BLOCK.replace("Docs", "Newer")
        self.assertEqual(grill.extract_proposal(BLOCK + "\ntext\n" + newer)["ops"][0]["title"], "Newer")

    def test_bad_blocks_are_errors(self):
        for text, msg in [("no block here", "no checklist-diff block"),
                          ("```checklist-diff\n{not json}\n```", "not valid JSON"),
                          ("```checklist-diff\n[1,2]\n```", "no ops"),
                          ('```checklist-diff\n{"ops": []}\n```', "no ops"),
                          ('```json\n{"ops": [{"op": "add"}]}\n```', "no checklist-diff block")]:
            with self.subTest(text=text):
                with self.assertRaisesRegex(grill.GrillError, msg):
                    grill.extract_proposal(text)

    def test_a_trailing_comma_in_the_newest_block_is_repaired(self):
        text = '```checklist-diff\n{"ops": [{"op": "add", "title": "Docs"},]}\n```'
        result = grill.extract_proposal(text)
        self.assertEqual(result["ops"][0]["title"], "Docs")
        self.assertIn("repair", result["warning"])

    def test_a_broken_newest_block_falls_back_to_the_older_one_with_a_warning(self):
        text = BLOCK.replace("Docs", "Old") + "\ntext\n" + "```checklist-diff\n{not json}\n```"
        result = grill.extract_proposal(text)
        self.assertEqual(result["ops"][0]["title"], "Old")
        self.assertIn("index 1", result["warning"])
        self.assertIn("block 0", result["warning"])

    def test_when_no_block_parses_it_raises(self):
        text = "```checklist-diff\n{not json}\n```\n```checklist-diff\n[1,2]\n```"
        with self.assertRaisesRegex(grill.GrillError, "none parses"):
            grill.extract_proposal(text)

    def test_the_newest_proposal_in_a_conversation_is_used(self):
        grill.start(self.slug, "feature", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": BLOCK.replace("Docs", "Old")},
            {"role": "user", "text": "no, change it"},
            {"role": "assistant", "text": BLOCK.replace("Docs", "New") + "\nThat's the plan."},
            {"role": "user", "text": "thanks"},
            {"marker": True, "role": "assistant", "text": BLOCK.replace("Docs", "Marker")},
        ]
        self.assertEqual(grill.proposal_from_session(self.slug, "chat-1-abc", self.root)["ops"][0]["title"], "New")

    def _item_session(self, ops, node="FF-2"):
        grill.start(self.slug, node, root=self.root)
        self.fake.transcript = [{"role": "assistant", "text": "```checklist-diff\n" + json.dumps({"ops": ops}) + "\n```"}]
        return grill.proposal_from_session(self.slug, "chat-1-abc", self.root)

    def test_an_item_grill_that_adds_a_copy_of_its_item_proposes_a_change_of_it(self):
        p = self._item_session([{"op": "add", "title": "  build the CORE ", "body": ["Better text."], "deps": ["FF-1"]}])
        op = p["ops"][0]
        self.assertEqual((op["op"], op["id"], op["body"], op["deps"]), ("change", "FF-2", ["Better text."], ["FF-1"]))
        self.assertIn("FF-2", p["warning"])

    def test_an_item_grill_add_with_another_title_stays_an_add(self):
        p = self._item_session([{"op": "add", "title": "Docs"}])
        self.assertEqual(p["ops"], [{"op": "add", "title": "Docs"}])
        self.assertNotIn("warning", p)

    def test_a_feature_grill_add_with_an_items_title_is_left_alone(self):
        p = self._item_session([{"op": "add", "title": "Build the core"}], node="feature")
        self.assertEqual(p["ops"][0]["op"], "add")

    def test_no_proposal_yet_and_unknown_sessions(self):
        grill.start(self.slug, "feature", root=self.root)
        self.fake.transcript = [{"role": "assistant", "text": "Q1 - what?"}]
        with self.assertRaisesRegex(grill.GrillError, "no checklist-diff proposal"):
            grill.proposal_from_session(self.slug, "chat-1-abc", self.root)
        with self.assertRaisesRegex(grill.GrillError, "no such grill session"):
            grill.proposal_from_session(self.slug, "chat-9-zzz", self.root)

    def test_a_reply_with_ops_under_another_tag_names_the_tag_problem(self):
        grill.start(self.slug, "feature", root=self.root)
        for tag in ("json", ""):
            self.fake.transcript = [{"role": "assistant", "text": "Plan:\n```" + tag + "\n{\"ops\": [{\"op\": \"add\", \"title\": \"X\"}]}\n```"}]
            with self.assertRaisesRegex(grill.GrillError, "page reads only blocks tagged checklist-diff"):
                grill.proposal_from_session(self.slug, "chat-1-abc", self.root)

    def test_a_block_with_another_tag_and_no_ops_keeps_the_old_message(self):
        grill.start(self.slug, "feature", root=self.root)
        for body in ('{"ops": []}', '{"name": "x"}', "not json", "[1]"):
            self.fake.transcript = [{"role": "assistant", "text": "```json\n" + body + "\n```"}]
            with self.assertRaisesRegex(grill.GrillError, "no checklist-diff proposal in this conversation yet"):
                grill.proposal_from_session(self.slug, "chat-1-abc", self.root)

    def test_the_protocol_documents_the_block_and_the_rules(self):
        text = grill.PROTOCOL_PATH.read_text(encoding="utf-8")
        for needle in ("```checklist-diff", '"op": "split"', "smaller tasks", "instead of a timer", "Filed items", '"pieces"', "the TASKS are its `pieces`", "appends new pieces"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
