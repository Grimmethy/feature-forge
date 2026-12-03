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


if __name__ == "__main__":
    unittest.main()
