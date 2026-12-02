"""Tests for POST /api/features/order in server/app.py through Flask's test client. Plain unittest; skipped where flask or markdown
is not installed. Each test gets its own temp features folder."""
import sys
import tempfile
import unittest
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import store
except ImportError:
    create_app = None
    store = None


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class FeaturesOrderRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = create_app(self.root).test_client()
        for title in ("Alpha", "Bravo", "Charlie"):
            r = self.client.post("/api/features", json={"title": title, "request": "x"})
            self.assertEqual(r.status_code, 201, r.get_json())

    def listed(self):
        return [f["slug"] for f in self.client.get("/api/features").get_json()]

    def post(self, order):
        return self.client.post("/api/features/order", json={"order": order})

    def test_valid_reorder(self):
        r = self.post(["charlie", "alpha", "bravo"])
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["order"], ["charlie", "alpha", "bravo"])
        self.assertEqual(body["feature_ranks"], {"charlie": 1, "alpha": 2, "bravo": 3})
        self.assertEqual(store.read_order(self.root), ["charlie", "alpha", "bravo"])

    def test_reorder_preserves_relative_order_of_unlisted(self):
        """Slugs not in body keep relative position after listed ones."""
        # First set a specific order
        self.assertEqual(self.post(["charlie", "bravo", "alpha"]).status_code, 200)
        # Now send partial order with only "alpha"
        r = self.post(["alpha"])
        self.assertEqual(r.status_code, 200, r.get_json())
        # "alpha" comes first, then unlisted slugs in their previous relative order: charlie before bravo
        self.assertEqual(r.get_json()["order"], ["alpha", "charlie", "bravo"])

    def test_duplicate_slug_rejected_and_order_unchanged(self):
        self.assertEqual(self.post(["bravo", "alpha", "charlie"]).status_code, 200)
        r = self.post(["alpha", "alpha"])
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["message"])
        self.assertEqual(store.read_order(self.root), ["bravo", "alpha", "charlie"])
        self.assertEqual(self.listed(), ["bravo", "alpha", "charlie"])

    def test_unknown_slug_rejected_and_order_unchanged(self):
        self.assertEqual(self.post(["bravo", "alpha", "charlie"]).status_code, 200)
        r = self.post(["alpha", "no-such-slug"])
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["message"])
        self.assertEqual(store.read_order(self.root), ["bravo", "alpha", "charlie"])
        self.assertEqual(self.listed(), ["bravo", "alpha", "charlie"])

    def test_get_features_returns_new_order_after_reorder(self):
        self.assertEqual(self.listed(), ["alpha", "bravo", "charlie"])
        self.assertEqual(self.post(["charlie", "bravo", "alpha"]).status_code, 200)
        self.assertEqual(self.listed(), ["charlie", "bravo", "alpha"])

    def test_missing_or_non_list_order_is_400(self):
        r = self.client.post("/api/features/order", json={})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/features/order", json={"order": "alpha"})
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["message"])


if __name__ == "__main__":
    unittest.main()
