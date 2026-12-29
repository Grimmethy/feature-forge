"""Tests for the feature order routes in server/app.py (GET and POST /api/features/order, POST /api/features/order/push) through Flask's test client.
No network: filing._urlopen is faked. Each test has its own temp features folder. Skipped where flask or markdown is not installed."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_skip_reason = "flask and markdown are not installed"
try:
    from server import app as appmod
    from server.core import filing, rank_push, store
except ImportError as _e:
    _missing = getattr(_e, "name", None)
    if _missing in ("flask", "markdown") or (_missing and _missing.startswith("flask.")):
        appmod = None
        _skip_reason = f"{_missing} is not installed"
    else:
        raise


@unittest.skipIf(appmod is None, _skip_reason)
class OrderRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        for title in ("Cherry", "Apple", "Banana"):
            store.create_feature(title, "x", self.root)
        self.client = appmod.create_app(self.root).test_client()
        self.posts, self.push_fails = [], False

        def fake_open(req, timeout=None):
            self.posts.append((req.full_url, json.loads(req.data.decode())))
            if self.push_fails:
                raise OSError("connection refused")
            return io.BytesIO(b'{"ok": true}')
        saved = filing._urlopen
        filing._urlopen = fake_open
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))

    def test_get_before_any_order_is_empty_and_never_pushed(self):
        got = self.client.get("/api/features/order").get_json()
        self.assertEqual((got["order"], got["ranks"], got["rankSync"]["synced"], got["rankSync"]["error"]), ([], {}, False, "never pushed"))
        self.assertEqual(self.posts, [])

    def test_post_saves_the_order_pushes_only_the_placed_features_and_answers_the_new_list(self):
        resp = self.client.post("/api/features/order", json={"order": ["cherry", "apple"]})
        got = resp.get_json()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(got["order"], ["cherry", "apple"])
        self.assertEqual(got["ranks"], {"cherry": 1, "apple": 2})
        self.assertEqual([f["slug"] for f in got["features"]], ["cherry", "apple", "banana"])      # the unplaced one follows, by name
        self.assertEqual(got["rankSync"]["synced"], True)
        self.assertEqual(len(self.posts), 1)
        self.assertTrue(self.posts[0][0].endswith("/api/feature-rank"))
        self.assertEqual(self.posts[0][1], {"cherry": 1, "apple": 2, "banana": None})  # the unplaced banana is sent with rank null
        self.assertEqual(store.read_order(self.root), ["cherry", "apple"])
        self.assertEqual(self.client.get("/api/features/order").get_json()["order"], ["cherry", "apple"])

    def test_post_replaces_the_saved_order_and_an_empty_list_unplaces_everything(self):
        self.client.post("/api/features/order", json={"order": ["cherry", "apple", "banana"]})
        self.client.post("/api/features/order", json={"order": ["banana"]})
        self.assertEqual(store.read_order(self.root), ["banana"])
        got = self.client.post("/api/features/order", json={"order": []}).get_json()
        self.assertEqual((got["order"], got["ranks"], got["rankSync"]["synced"]), ([], {}, True))
        self.assertEqual(len(self.posts), 3, "an empty order still sends every open feature")
        self.assertEqual(self.posts[-1][1], {"cherry": None, "apple": None, "banana": None})

    def test_a_refused_order_saves_nothing_and_pushes_nothing(self):
        store.write_order(self.root, ["apple"])
        for body, words in (({"order": "cherry"}, "list of feature slugs"), ({"order": ["cherry", 3]}, "list of feature slugs"), ({"order": ["cherry", ""]}, "list of feature slugs"),
                            ({}, "list of feature slugs"), ({"order": ["cherry", "cherry"]}, "twice"), ({"order": ["cherry", "durian"]}, "no such feature: durian")):
            resp = self.client.post("/api/features/order", json=body)
            self.assertEqual(resp.status_code, 400, body)
            self.assertIn(words, resp.get_json()["error"])
        self.assertEqual(store.read_order(self.root), ["apple"])
        self.assertEqual(self.posts, [])

    def test_a_failed_push_never_blocks_the_save_and_retry_now_clears_it(self):
        self.push_fails = True
        resp = self.client.post("/api/features/order", json={"order": ["banana", "cherry"]})
        got = resp.get_json()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(store.read_order(self.root), ["banana", "cherry"])
        self.assertEqual(got["rankSync"]["synced"], False)
        self.assertIn("connection refused", got["rankSync"]["error"])
        self.assertEqual(self.client.get("/api/features/order").get_json()["rankSync"]["synced"], False)
        self.push_fails = False
        again = self.client.post("/api/features/order/push").get_json()
        self.assertEqual((again["rankSync"]["synced"], again["rankSync"]["count"], again["rankSync"]["error"]), (True, 3, None))
        self.assertEqual(self.posts[-1][1], {"banana": 1, "cherry": 2, "apple": None})
        self.assertEqual(rank_push.state(self.root)["synced"], True)


if __name__ == "__main__":
    unittest.main()
