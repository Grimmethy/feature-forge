"""Superseded items: parsing, round-trip rendering, corrected n/m counts, and the 409 file refusal.

All data lives in a temporary checklist root; no real checklist.md is touched.
"""
import os
import tempfile
import unittest
from pathlib import Path

from server.app import create_app
from server.core import checklist, store

SUPERSEDED_FIXTURE = "# Checklist\n\n- [ ] FF-2 Old approach <!-- superseded: FF-3 -->\n- [ ] FF-3 New approach\n"
FREE_TEXT_FIXTURE = "# Checklist\n\n- [ ] FF-4 Dup item <!-- superseded: duplicate of earlier work -->\n"
COUNTS_FIXTURE = (
    "# Checklist\n\n"
    "- [x] FF-1 Done item\n"
    "- [ ] FF-2 Old approach <!-- superseded: FF-3 -->\n"
    "- [ ] FF-3 New approach\n"
)


def _tree(root: Path) -> set:
    return {os.path.relpath(os.path.join(d, f), root) for d, _, files in os.walk(root) for f in files}


class SupersededParseTests(unittest.TestCase):
    def test_superseded_ff_marker_sets_superseded_by(self):
        entries = checklist.parse(SUPERSEDED_FIXTURE)
        old = next(i for i in checklist.items(entries) if i["id"] == "FF-2")
        self.assertEqual(old["supersededBy"], "FF-3")

    def test_item_without_marker_has_no_superseded_by(self):
        entries = checklist.parse(SUPERSEDED_FIXTURE)
        new = next(i for i in checklist.items(entries) if i["id"] == "FF-3")
        self.assertIsNone(new["supersededBy"])

    def test_free_text_superseded_still_parses_as_before(self):
        entries = checklist.parse(FREE_TEXT_FIXTURE)
        item = checklist.items(entries)[0]
        self.assertIsNone(item["supersededBy"])
        self.assertEqual(item["meta"]["superseded"], "duplicate of earlier work")

    def test_round_trip_render_of_parse_is_identity(self):
        for text in (SUPERSEDED_FIXTURE, FREE_TEXT_FIXTURE, COUNTS_FIXTURE):
            self.assertEqual(checklist.render(checklist.parse(text)), text)


class SupersededRouteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.app = create_app(self.root)
        self.slug = store.create_feature("Superseded demo", "req", self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _set_checklist(self, text):
        store.write_file(self.slug, "checklist.md", text, self.root)

    def test_progress_header_excludes_superseded_items(self):
        self._set_checklist(COUNTS_FIXTURE)
        with self.app.test_client() as client:
            resp = client.get(f"/api/features/{self.slug}/checklist")
        self.assertEqual(resp.status_code, 200)
        # FF-2 is superseded: n counts ticked live items (FF-1), m counts live items (FF-1, FF-3).
        self.assertEqual(resp.headers["X-Checklist-Progress"], "1/2")
        by_id = {i["id"]: i for i in resp.get_json()}
        self.assertEqual(by_id["FF-2"]["supersededBy"], "FF-3")
        self.assertIsNone(by_id["FF-3"]["supersededBy"])

    def test_file_route_returns_409_and_writes_nothing_for_superseded_item(self):
        self._set_checklist(SUPERSEDED_FIXTURE)
        before_text = store.read_file(self.slug, "checklist.md", self.root)
        before_tree = _tree(self.root)
        with self.app.test_client() as client:
            resp = client.post(f"/api/features/{self.slug}/checklist/FF-2/file", json={})
        self.assertEqual(resp.status_code, 409)
        self.assertIn("superseded", resp.get_json().get("error", ""))
        self.assertEqual(store.read_file(self.slug, "checklist.md", self.root), before_text)
        self.assertEqual(_tree(self.root), before_tree)


if __name__ == "__main__":
    unittest.main()
