"""create_feature pushes the order to Agent Manager; a failed push never fails the create.

The dashboard call (filing._post) is monkey-patched, so no network is reached.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from server.core import filing, rank_push, store  # noqa: E402


class CreateFeatureRankPushTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "features"
        self.root.mkdir(parents=True)
        # An order already saved, so the new slug is appended to it.
        (self.root / store.ORDER_FILE).write_text(json.dumps(["existing-feature"]), encoding="utf-8")
        # An existing open feature, so the map sent to the dashboard is not empty.
        existing = self.root / "existing-feature"
        existing.mkdir()
        (existing / "request.md").write_text("# Existing feature\n\nbody\n", encoding="utf-8")
        (existing / "checklist.md").write_text("# Checklist\n\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_successful_push_includes_new_slug_and_todays_timestamp(self):
        sent = []

        def fake_post(route, payload):
            sent.append((route, payload))

        with mock.patch.object(filing, "_post", side_effect=fake_post):
            slug = store.create_feature("Brand New Thing", "do the thing", root=self.root)

        self.assertEqual(slug, "brand-new-thing")
        self.assertEqual(len(sent), 1)
        route, payload = sent[0]
        self.assertEqual(route, rank_push.ROUTE)
        self.assertIn(slug, payload)

        state = rank_push.state(self.root)
        self.assertTrue(state["synced"])
        self.assertIsNone(state["error"])
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.assertTrue(str(state["at"]).startswith(today), state["at"])

    def test_failed_push_keeps_feature_and_records_error(self):
        def fake_post(route, payload):
            raise filing.FilingError("dashboard unreachable")

        with mock.patch.object(filing, "_post", side_effect=fake_post):
            slug = store.create_feature("Failing Push", "req text", root=self.root)

        self.assertEqual(slug, "failing-push")
        self.assertTrue((self.root / slug).is_dir())
        self.assertTrue((self.root / slug / "request.md").is_file())

        state = rank_push.state(self.root)
        self.assertFalse(state["synced"])
        self.assertTrue(state["error"])
        self.assertIn("dashboard unreachable", state["error"])


if __name__ == "__main__":
    unittest.main()
