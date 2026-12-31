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
    from server.core import filing, store
except ImportError:
    create_app = None
    store = filing = None


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class FeaturesOrderRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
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
        self.assertEqual(body["ranks"], {"charlie": 1, "alpha": 2, "bravo": 3})
        self.assertEqual(store.read_order(self.root), ["charlie", "alpha", "bravo"])

    def test_a_slug_left_out_of_the_body_is_unplaced(self):
        """The body REPLACES the saved order: a drag below the line in Sort mode unranks a feature."""
        self.assertEqual(self.post(["charlie", "bravo", "alpha"]).status_code, 200)
        r = self.post(["alpha"])
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["order"], ["alpha"])
        self.assertEqual(r.get_json()["ranks"], {"alpha": 1})
        self.assertEqual(store.read_order(self.root), ["alpha"])

    def test_one_route_saves_the_order_and_answers_what_the_page_reads(self):
        rules = [r for r in self.client.application.url_map.iter_rules() if r.rule == "/api/features/order" and "POST" in r.methods]
        self.assertEqual(len(rules), 1)
        body = self.post(["bravo", "alpha"]).get_json()
        self.assertEqual([f["slug"] for f in body["features"]], ["bravo", "alpha", "charlie"])
        self.assertIn("synced", body["rankSync"])

    def test_a_saved_name_with_no_feature_folder_is_not_answered(self):
        store.write_order(self.root, ["zz-gone", "bravo", "alpha"])
        got = self.client.get("/api/features/order").get_json()
        self.assertEqual(got["order"], ["bravo", "alpha"])
        self.assertEqual(self.post(got["order"]).status_code, 200)
        self.assertEqual(store.read_order(self.root), ["bravo", "alpha"])

    def test_a_body_that_is_not_an_object_is_400(self):
        r = self.client.post("/api/features/order", json=["alpha"])
        self.assertEqual(r.status_code, 400, r.get_json())

    def test_duplicate_slug_rejected_and_order_unchanged(self):
        self.assertEqual(self.post(["bravo", "alpha", "charlie"]).status_code, 200)
        r = self.post(["alpha", "alpha"])
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["error"])
        self.assertEqual(store.read_order(self.root), ["bravo", "alpha", "charlie"])
        self.assertEqual(self.listed(), ["bravo", "alpha", "charlie"])

    def test_unknown_slug_rejected_and_order_unchanged(self):
        self.assertEqual(self.post(["bravo", "alpha", "charlie"]).status_code, 200)
        r = self.post(["alpha", "no-such-slug"])
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["error"])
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
        self.assertTrue(r.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
