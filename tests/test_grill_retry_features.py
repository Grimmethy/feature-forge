"""POST /api/grill/sessions/<session_id>/retry: the retry route searches every feature.
Plain unittest through Flask's test client; skipped where flask is not installed.
The chat plugin call (grill._call) is stubbed.

This is the first step in a chain: step 2 adds the Retry button UI.
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import filing, grill, store
except ImportError:
    create_app = None
    grill = filing = store = None


@unittest.skipIf(create_app is None, "flask is not installed")
class GrillRetryFeaturesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        self.client = create_app(self.root).test_client()
        # Create three features: Alpha, Beta, Gamma.
        for title in ("Alpha", "Beta", "Gamma"):
            r = self.client.post("/api/features", json={"title": title, "request": "test"})
            self.assertEqual(r.status_code, 201, r.get_json())

    def test_retry_answers_200_with_round_when_session_is_in_last_feature(self):
        """A session saved in the last of three features is found and retried."""
        r = self.client.get("/api/features")
        self.assertEqual(r.status_code, 200)
        gamma = r.get_json()[-1]["slug"]
        sid = "chat-gamma"
        grill.save_meta(gamma, {
            "id": sid, "feature": gamma, "node": "feature",
            "started": "2026-12-01T10:00:00", "saved": False,
            "failed": {"at": "2026-12-01T11:00:00", "exit": 9, "signal": "SIGKILL",
                       "message": "test", "last_round": 3},
        }, self.root)
        with mock.patch.object(grill, "_call", return_value={"transcript": []}):
            r = self.client.post(f"/api/grill/sessions/{sid}/retry")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["session_id"], sid)
        self.assertEqual(body["round"], 3)
        # The failed state should be cleared in the saved meta.
        reloaded = grill.load_meta(gamma, sid, self.root)
        self.assertNotIn("failed", reloaded)

    def test_unknown_session_id_answers_404_with_no_such_grill_session(self):
        """A session id that no feature holds returns 404 with the standard missing-session text."""
        r = self.client.post("/api/grill/sessions/chat-nope/retry")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no such grill session", r.get_json()["error"])

    def test_a_lookup_store_error_in_an_earlier_feature_is_skipped(self):
        """If an earlier feature's load_meta raises StoreError, the route still finds the session in a later feature."""
        r = self.client.get("/api/features")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        alpha = data[0]["slug"]
        gamma = data[-1]["slug"]
        sid = "chat-gamma"
        grill.save_meta(gamma, {
            "id": sid, "feature": gamma, "node": "feature",
            "started": "2026-12-01T10:00:00", "saved": False,
            "failed": {"at": "2026-12-01T11:00:00", "exit": 9, "signal": "SIGKILL",
                       "message": "test", "last_round": 3},
        }, self.root)
        # Make load_meta on alpha raise StoreError.
        original_load = grill.load_meta
        def broken_load(s, sid, root=None):
            if s == alpha:
                raise store.StoreError("broken feature folder")
            return original_load(s, sid, root)
        with mock.patch.object(grill, "load_meta", side_effect=broken_load):
            r = self.client.post(f"/api/grill/sessions/{sid}/retry")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["session_id"], sid)
        self.assertEqual(body["round"], 3)


    def test_retry_finds_session_in_first_feature(self):
        """A session saved in the first of three features is found and its failed state is cleared."""
        r = self.client.get("/api/features")
        self.assertEqual(r.status_code, 200)
        alpha = r.get_json()[0]["slug"]
        sid = "chat-alpha"
        grill.save_meta(alpha, {
            "id": sid, "feature": alpha, "node": "feature",
            "started": "2026-12-01T10:00:00", "saved": False,
            "failed": {"at": "2026-12-01T11:00:00", "exit": 9, "signal": "SIGKILL",
                       "message": "test", "last_round": 3},
        }, self.root)
        r = self.client.post(f"/api/grill/sessions/{sid}/retry")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["session_id"], sid)
        self.assertEqual(body["round"], 3)
        reloaded = grill.load_meta(alpha, sid, self.root)
        self.assertNotIn("failed", reloaded)

    def test_retry_finds_session_in_middle_feature_and_returns_round_7(self):
        """A session saved in the middle feature with last_round 7 is found; the round is 7 and the session is not restarted."""
        r = self.client.get("/api/features")
        self.assertEqual(r.status_code, 200)
        beta = r.get_json()[1]["slug"]
        sid = "chat-beta"
        grill.save_meta(beta, {
            "id": sid, "feature": beta, "node": "feature",
            "started": "2026-12-01T10:00:00", "saved": False,
            "failed": {"at": "2026-12-01T11:00:00", "exit": 9, "signal": "SIGKILL",
                       "message": "test", "last_round": 7},
        }, self.root)
        r = self.client.post(f"/api/grill/sessions/{sid}/retry")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["session_id"], sid)
        self.assertEqual(body["round"], 7)
        self.assertFalse(body.get("restarted"))
        reloaded = grill.load_meta(beta, sid, self.root)
        self.assertNotIn("failed", reloaded)


if __name__ == "__main__":
    unittest.main()
