"""Tests for grill_proposal endpoint error handling.

Covers the case where a proposal's dependency list contains a non-whole-item
id (e.g. 'FF-1b') and the endpoint must return 400 with a JSON error body.
"""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app import create_app
from server.core import grill, store

CHECKLIST = """# Checklist: Thing

- [x] FF-1 Scaffold <!-- task: adhoc-1 premium: true deps: filed: 2026-11-13 manual: true -->
- [ ] FF-2 Build the core <!-- premium: true deps: FF-1 -->
  Write server/core/core.py with tests.
  Acceptance: tests pass.
- [ ] FF-3 Wire the routes <!-- deps: FF-2 -->
"""

BLOCK_WITH_BAD_DEP = '```checklist-diff\n{"ops": [{"op": "add", "title": "Docs", "deps": ["FF-1b"]}]}\n```'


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


class GrillProposalErrorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Thing", "build a thing", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)
        self.fake = FakeChat()
        saved = grill._urlopen
        grill._urlopen = self.fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", saved))
        self.app = create_app(root=self.root)
        self.client = self.app.test_client()

    def test_bad_dependency_returns_400_with_json_error(self):
        """A proposal with deps=['FF-1b'] returns 400 and names the bad dep."""
        grill.start(self.slug, "FF-2", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": BLOCK_WITH_BAD_DEP},
        ]
        resp = self.client.post(
            f"/api/grill/{self.slug}/chat-1-abc/proposal"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content_type, "application/json")
        body = resp.get_json()
        self.assertIn("error", body)
        self.assertIn("FF-1b", body["error"])
        self.assertIn("dependencies must be whole items like FF-1", body["error"])


class TestGrillProposalRoundsFromSession(unittest.TestCase):
    """Tests for grill.proposal_rounds_from_session()."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = store.create_feature("Thing", "build a thing", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)
        self.fake = FakeChat()
        saved = grill._urlopen
        grill._urlopen = self.fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", saved))

    def test_returns_rounds_in_forward_order(self):
        """Rounds are returned in the order they appear in the transcript."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Round 1"}]}\n```'},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Round 2"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["rounds"]), 2)
        self.assertEqual(result["rounds"][0]["round"], 1)
        self.assertEqual(result["rounds"][1]["round"], 2)

    def test_ff_ids_sequential_across_rounds(self):
        """FF ids are assigned sequentially across all rounds, never restarting."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 2"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        ops = result["rounds"][0]["operations"] + result["rounds"][1]["operations"]
        self.assertEqual(ops[0]["id"], "FF-1")
        self.assertEqual(ops[1]["id"], "FF-2")

    def test_operations_keyed_by_round_and_position(self):
        """Each operation is keyed by its (round, position)."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}, {"op": "add", "title": "Op 2"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        ops = result["rounds"][0]["operations"]
        self.assertEqual(ops[0]["round"], 1)
        self.assertEqual(ops[0]["position"], 1)
        self.assertEqual(ops[1]["round"], 1)
        self.assertEqual(ops[1]["position"], 2)

    def test_skips_non_assistant_messages(self):
        """Non-assistant messages are skipped."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "user", "text": "Hello"},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["rounds"]), 1)
        self.assertEqual(result["rounds"][0]["round"], 1)

    def test_skips_marker_messages(self):
        """Messages with a marker field are skipped."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "marker": True, "text": "some marker"},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["rounds"]), 1)

    def test_skips_messages_without_proposal_re(self):
        """Messages that don't match PROPOSAL_RE are skipped."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": "Just a regular message"},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["rounds"]), 1)

    def test_adds_warning_for_unparseable_round(self):
        """A round that fails to parse adds a warning but doesn't break the result."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\ninvalid json\n```'},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("round 1", result["warnings"][0]["message"])
        self.assertEqual(len(result["rounds"]), 1)

    def test_returns_empty_for_no_proposals(self):
        """No proposals returns empty rounds and warnings."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": "No proposal here"},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(result["rounds"], [])
        self.assertEqual(result["warnings"], [])

    def test_round_number_includes_non_proposal_assistant_messages(self):
        """Round numbering counts all assistant messages, not just those with proposals.

        This catches the mutation where `round_no += 1` is moved after the PROPOSAL_RE check,
        which would cause round numbers to only increment for proposal messages.
        """
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": "Just explaining something"},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["rounds"]), 1)
        self.assertEqual(result["rounds"][0]["round"], 2)

    def test_warning_includes_round_number(self):
        """Warnings include the round number that failed to parse."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\ninvalid json\n```'},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(result["warnings"][0]["round"], 1)
        self.assertIn("round 1", result["warnings"][0]["message"])

    def test_operations_from_multiple_rounds_have_correct_round_numbers(self):
        """Operations from different rounds retain their round number."""
        grill.start(self.slug, "FF-1", root=self.root)
        self.fake.transcript = [
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 1"}]}\n```'},
            {"role": "assistant", "text": '```checklist-diff\n{"ops": [{"op": "add", "title": "Op 2"}]}\n```'},
        ]
        result = grill.proposal_rounds_from_session(self.slug, "chat-1-abc", root=self.root)
        all_ops = result["rounds"][0]["operations"] + result["rounds"][1]["operations"]
        self.assertEqual(all_ops[0]["round"], 1)
        self.assertEqual(all_ops[1]["round"], 2)


if __name__ == "__main__":
    unittest.main()
