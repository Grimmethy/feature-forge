"""Tests for POST /prior-art/license-override in server/app.py, through Flask's test client on a temp features folder.
Plain unittest. Skipped (not failed) where flask or markdown is not installed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import filing, store
except ImportError:
    create_app = filing = store = None


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class LicenseOverrideRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        self.client = create_app(self.root).test_client()
        r = self.client.post("/api/features", json={"title": "Alpha Thing", "request": "build alpha"})
        self.assertEqual(r.status_code, 201)
        self.slug = "alpha-thing"
        self.feature_dir = store.feature_dir(self.slug, self.root)
        self.overrides_file = Path(self.feature_dir) / "license-overrides.json"
        self.url = "https://example.com/repo"

    def post(self, body):
        return self.client.post("/prior-art/license-override", json=body)

    def valid_body(self, **changes):
        body = {"slug": self.slug, "url": self.url, "label": "allow-use", "reason": "owner checked the license"}
        body.update(changes)
        return body

    def test_missing_slug_is_400_and_writes_nothing(self):
        body = self.valid_body()
        del body["slug"]
        r = self.post(body)
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.get_json())
        self.assertFalse(self.overrides_file.exists())

    def test_missing_url_is_400_and_writes_nothing(self):
        body = self.valid_body()
        del body["url"]
        r = self.post(body)
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.get_json())
        self.assertFalse(self.overrides_file.exists())

    def test_invalid_label_is_400_and_writes_nothing(self):
        r = self.post(self.valid_body(label="not-a-label"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.get_json())
        self.assertFalse(self.overrides_file.exists())

    def test_valid_body_saves_and_returns_row(self):
        r = self.post(self.valid_body())
        self.assertEqual(r.status_code, 200)
        row = r.get_json()
        self.assertEqual(row["url"], self.url)
        self.assertEqual(row["label"], "allow-use")
        self.assertEqual(row["reason"], "owner checked the license")
        self.assertTrue(row["at"])
        saved = json.loads(self.overrides_file.read_text(encoding="utf-8"))
        self.assertIn(self.url, saved)
        self.assertEqual(saved[self.url]["label"], "allow-use")
        self.assertEqual(saved[self.url]["reason"], "owner checked the license")

    def test_write_error_is_500_json_not_success(self):
        with mock.patch("server.core.license_overrides.write_override", side_effect=OSError("disk full")):
            r = self.post(self.valid_body())
        self.assertEqual(r.status_code, 500)
        body = r.get_json()
        self.assertIn("error", body)
        self.assertNotIn("label", body)
        self.assertFalse(body.get("ok", False))


if __name__ == "__main__":
    unittest.main()
