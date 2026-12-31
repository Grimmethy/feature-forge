"""Route tests for POST /api/features/<slug>/checklist/items refusals.

Each refusal must return a mapped status code with a non-empty JSON `error`.
All data lives in a temporary checklist root; no real checklist.md is touched.
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server.app import create_app
from server.core import store


class ChecklistItemRefusalTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.app = create_app(self.root)
        self.slug = store.create_feature("Demo feature", "req", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist\n\n- [ ] FF-1 existing\n", self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _post(self, slug, payload):
        with self.app.test_client() as client:
            return client.post(f"/api/features/{slug}/checklist/items", json=payload)

    def test_blank_title_returns_400_with_error(self):
        resp = self._post(self.slug, {"title": "   "})
        self.assertEqual(resp.status_code, 400)
        error = resp.get_json().get("error")
        self.assertTrue(error and error.strip())

    def test_unknown_feature_returns_404_with_error(self):
        resp = self._post("no-such-feature", {"title": "Refused entry"})
        self.assertEqual(resp.status_code, 404)
        error = resp.get_json().get("error")
        self.assertTrue(error and error.strip())

    def test_store_error_during_write_returns_409_with_error(self):
        original = store.read_file(self.slug, "checklist.md", self.root)
        with mock.patch.object(store, "write_file", side_effect=store.StoreError("disk is full")):
            resp = self._post(self.slug, {"title": "Write fails"})
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json().get("error"), "disk is full")
        self.assertEqual(store.read_file(self.slug, "checklist.md", self.root), original)


if __name__ == "__main__":
    unittest.main()
