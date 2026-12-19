"""Tests for tag routes in server/app.py: GET /api/tags, PUT /api/features/<slug>/tags,
and POST /api/features with tags. Plain unittest; skipped where flask or markdown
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
class TagRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        self.client = create_app(self.root).test_client()

    def test_get_tags_empty(self):
        """No features yet: all_tags returns an empty list."""
        r = self.client.get("/api/tags")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json(), [])

    def test_get_tags_lists_counts(self):
        """GET /api/tags returns every tag with its feature count."""
        s1 = self.client.post("/api/features", json={"title": "Alpha", "request": "tags: a, b"}).get_json()["slug"]
        s2 = self.client.post("/api/features", json={"title": "Bravo", "request": "tags: b, c"}).get_json()["slug"]
        body = self.client.get("/api/tags").get_json()
        by_tag = {t["tag"]: t for t in body}
        self.assertEqual(by_tag["a"]["count"], 1)
        self.assertEqual(by_tag["b"]["count"], 2)
        self.assertEqual(by_tag["c"]["count"], 1)
        self.assertEqual(len(body), 3)

    def test_put_tags_returns_new_list_and_persists(self):
        """PUT /api/features/<slug>/tags updates and returns the normalised list."""
        slug = self.client.post("/api/features", json={"title": "Alpha", "request": "x"}).get_json()["slug"]
        r = self.client.put(f"/api/features/{slug}/tags", json={"tags": ["x", "y", "x"]})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json(), ["x", "y"])
        # Persisted in request.md
        text = store.read_file(slug, "request.md", self.root)
        self.assertIn("tags: x, y", text)

    def test_put_tags_must_be_a_list(self):
        """PUT with a non-list body or non-list tags is 400."""
        slug = self.client.post("/api/features", json={"title": "Alpha", "request": "x"}).get_json()["slug"]
        r = self.client.put(f"/api/features/{slug}/tags", json={"tags": "not-a-list"})
        self.assertEqual(r.status_code, 400, r.get_json())
        r = self.client.put(f"/api/features/{slug}/tags", json={"not_tags": ["a"]})
        self.assertEqual(r.status_code, 400, r.get_json())

    def test_put_invalid_tag_is_400_with_message(self):
        """PUT with an invalid tag returns 400 with the ValueError message."""
        slug = self.client.post("/api/features", json={"title": "Alpha", "request": "x"}).get_json()["slug"]
        r = self.client.put(f"/api/features/{slug}/tags", json={"tags": ["has space"]})
        self.assertEqual(r.status_code, 400, r.get_json())
        self.assertIn("error", r.get_json())

    def test_put_unknown_slug_is_404(self):
        """PUT for a slug that does not exist returns 404 via the store handler."""
        r = self.client.put("/api/features/nope/tags", json={"tags": ["a"]})
        self.assertEqual(r.status_code, 404, r.get_json())

    def test_post_with_tags_success(self):
        """POST /api/features with tags creates the feature and writes the line."""
        r = self.client.post("/api/features", json={"title": "Alpha", "request": "x", "tags": ["a", "b"]})
        self.assertEqual(r.status_code, 201, r.get_json())
        slug = r.get_json()["slug"]
        text = store.read_file(slug, "request.md", self.root)
        self.assertIn("tags: a, b", text)

    def test_post_with_invalid_tags_is_400(self):
        """POST /api/features with an invalid tag returns 400 with the message."""
        r = self.client.post("/api/features", json={"title": "Alpha", "request": "x", "tags": ["has space"]})
        self.assertEqual(r.status_code, 400, r.get_json())
        self.assertIn("error", r.get_json())

    def test_post_without_tags(self):
        """POST /api/features without tags works as before."""
        r = self.client.post("/api/features", json={"title": "Alpha", "request": "x"})
        self.assertEqual(r.status_code, 201, r.get_json())
        slug = r.get_json()["slug"]
        text = store.read_file(slug, "request.md", self.root)
        self.assertNotIn("tags:", text)


if __name__ == "__main__":
    unittest.main()
