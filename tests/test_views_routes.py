"""Tests for the view routes in server/app.py through Flask's test client. Plain unittest; skipped where flask or markdown is not
installed."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from server import app as appmod
    from server.core import store
except ImportError:
    appmod = None


@unittest.skipIf(appmod is None, "flask and markdown are not installed")
class ViewRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.root.mkdir()
        registry = Path(tmp.name) / "projects.json"   # an empty registry: the views must not read this machine's real task queues
        registry.write_text("[]", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"FEATUREFORGE_PROJECTS": str(registry)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = appmod.create_app(self.root).test_client()
        self.slug = store.create_feature("One", "x\nrepo: alpha", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist: One\n\n- [ ] FF-1 a <!-- deps: -->\n- [ ] FF-2 b <!-- task: t deps: FF-1 -->\n", self.root)

    def test_board(self):
        cols = self.client.get("/api/views/board").get_json()["columns"]
        self.assertEqual([c["id"] for c in cols["Not filed"]], ["FF-1"])
        self.assertEqual([c["id"] for c in cols["In flight"]], ["FF-2"])
        self.assertEqual(cols["Done"], [])

    def test_repos(self):
        groups = self.client.get("/api/views/repos").get_json()
        self.assertEqual([(g["repo"], g["total"]) for g in groups], [("alpha", 2)])

    def test_graph_is_svg(self):
        r = self.client.get(f"/api/features/{self.slug}/graph.svg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/svg+xml")
        self.assertIn('data-id="FF-2"', r.get_data(as_text=True))

    def test_graph_of_an_unknown_feature_is_404(self):
        self.assertEqual(self.client.get("/api/features/nope/graph.svg").status_code, 404)

    def test_board_tags_filter_and(self):
        """Only features with ALL selected tags appear when tags is set."""
        store.write_file(self.slug, "request.md", "repo: alpha\ntags: urgent, high\n", self.root)
        slug2 = store.create_feature("Two", "x\nrepo: alpha\ntags: urgent\n", self.root)
        store.write_file(slug2, "checklist.md", "- [ ] item\n", self.root)

        resp = self.client.get("/api/views/board?tags=urgent,high")
        all_cards = [c for col in resp.get_json()["columns"].values() for c in col]
        slugs = [c["slug"] for c in all_cards]
        self.assertIn(self.slug, slugs)
        self.assertNotIn(slug2, slugs)

    def test_board_tags_parent_matching(self):
        """tag_matches accepts a prefix of a feature's tag (parent aggregation)."""
        store.write_file(self.slug, "request.md", "repo: alpha\ntags: effort/medium\n", self.root)
        resp = self.client.get("/api/views/board?tags=effort")
        all_cards = [c for col in resp.get_json()["columns"].values() for c in col]
        slugs = [c["slug"] for c in all_cards]
        self.assertIn(self.slug, slugs)

    def test_repos_tags_filter(self):
        """by_repo honours the tags filter the same way as board."""
        slug2 = store.create_feature("Two", "x\nrepo: beta\ntags: urgent\n", self.root)
        store.write_file(slug2, "checklist.md", "- [ ] item\n", self.root)
        resp = self.client.get("/api/views/repos?tags=urgent")
        groups = resp.get_json()
        repos = {g["repo"] for g in groups}
        # Only the feature with "urgent" tag should appear (repo: beta)
        self.assertNotIn("alpha", repos)
        self.assertIn("beta", repos)
        # The untagged feature from setUp should NOT appear
        all_features = [f for g in groups for f in g["features"]]
        self.assertNotIn(self.slug, [f["slug"] for f in all_features])
        self.assertIn(slug2, [f["slug"] for f in all_features])

    def test_by_tag_multi_tag_duplication(self):
        """A feature with multiple tags appears in each tag's group."""
        store.write_file(self.slug, "request.md", "repo: alpha\ntags: urgent, high\n", self.root)
        resp = self.client.get("/api/views/tags")
        groups = resp.get_json()["groups"]
        urgent_g = next(g for g in groups if g["tag"] == "urgent")
        high_g = next(g for g in groups if g["tag"] == "high")
        self.assertEqual(len(urgent_g["features"]), 1)
        self.assertEqual(len(high_g["features"]), 1)
        self.assertEqual(urgent_g["features"][0]["slug"], high_g["features"][0]["slug"])

    def test_by_tag_untagged_last(self):
        """Untagged features appear in a final group with tag ''."""
        slug2 = store.create_feature("Two", "x\nrepo: alpha\n", self.root)
        store.write_file(slug2, "checklist.md", "- [ ] item\n", self.root)
        resp = self.client.get("/api/views/tags")
        groups = resp.get_json()["groups"]
        self.assertTrue(all(g["tag"] != "" for g in groups[:-1]))
        self.assertEqual(groups[-1]["tag"], "")
        slugs = [f["slug"] for f in groups[-1]["features"]]
        self.assertIn(slug2, slugs)

    def test_by_tag_tags_param_filter(self):
        """by_tag with tags filter returns only the requested tag groups (plus untagged last)."""
        slug2 = store.create_feature("Two", "x\nrepo: alpha\ntags: urgent\n", self.root)
        store.write_file(slug2, "checklist.md", "- [ ] item\n", self.root)
        resp = self.client.get("/api/views/tags?tags=urgent")
        groups = resp.get_json()["groups"]
        tagged = [g for g in groups if g["tag"] != ""]
        self.assertEqual([g["tag"] for g in tagged], ["urgent"])
        self.assertEqual(groups[-1]["tag"], "")

    def test_board_no_tags_returns_all(self):
        """board with no tags param returns every feature (baseline)."""
        cols = self.client.get("/api/views/board").get_json()["columns"]
        all_cards = [c for col in cols.values() for c in col]
        # setUp creates one feature with two checklist items (FF-1, FF-2)
        self.assertEqual(len(all_cards), 2)
        slugs = {c["slug"] for c in all_cards}
        self.assertEqual(slugs, {self.slug})


if __name__ == "__main__":
    unittest.main()
