"""GET /api/grill/<slug>/<sid>: a saved grill session and its transcript, so the panel can reopen it. Plain unittest through Flask's test client;
skipped where flask or markdown is not installed. The chat plugin call (grill._call) is stubbed."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import filing, grill
except ImportError:
    create_app = None
    grill = filing = None


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class GrillSessionRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        self.client = create_app(self.root).test_client()
        r = self.client.post("/api/features", json={"title": "Alpha", "request": "x"})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.slug = r.get_json()["slug"]
        grill.save_meta(self.slug, {"id": "chat-1", "feature": self.slug, "node": "feature", "started": "2026-12-01T10:00:00", "saved": False}, self.root)

    def test_returns_the_record_and_the_transcript(self):
        t = [{"role": "user", "text": "seed"}, {"role": "assistant", "text": "Q1?"}]
        with mock.patch.object(grill, "_call", return_value={"transcript": t}) as call:
            r = self.client.get(f"/api/grill/{self.slug}/chat-1")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["meta"]["id"], "chat-1")
        self.assertEqual(body["transcript"], t)
        call.assert_called_once_with("GET", "/api/chat/chat-1")

    def test_unknown_session_is_404_with_a_reason(self):
        r = self.client.get(f"/api/grill/{self.slug}/chat-nope")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no such grill session", r.get_json()["error"])

    def test_chat_plugin_down_is_502_with_a_reason(self):
        with mock.patch.object(grill, "_urlopen", side_effect=OSError("refused")):
            r = self.client.get(f"/api/grill/{self.slug}/chat-1")
        self.assertEqual(r.status_code, 502)
        self.assertIn("chat plugin unavailable", r.get_json()["error"])

    def test_the_sessions_list_route_still_answers(self):
        r = self.client.get(f"/api/grill/{self.slug}/sessions")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([m["id"] for m in r.get_json()], ["chat-1"])


if __name__ == "__main__":
    unittest.main()
