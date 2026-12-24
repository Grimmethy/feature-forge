import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server.core import checklist, store


class NextFreeIdTests(unittest.TestCase):
    def test_empty_list_gives_ff1(self):
        self.assertEqual(checklist.next_free_id([]), "FF-1")

    def test_max_plus_one_ignoring_idless(self):
        items = [{"id": "FF-2"}, {"id": "FF-5"}, {"id": ""}]
        self.assertEqual(checklist.next_free_id(items), "FF-6")


class AddItemTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.slug = store.create_feature("Demo feature", "req", self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, text):
        store.write_file(self.slug, "checklist.md", text, self.root)

    def _read(self):
        return store.read_file(self.slug, "checklist.md", self.root)

    def test_blank_title_raises_and_writes_nothing(self):
        self._write("# Checklist\n\n")
        with mock.patch.object(store, "write_file") as wf:
            for t in ("", "   "):
                with self.assertRaises(ValueError):
                    checklist.add_item(self.slug, t, "x", root=self.root)
            wf.assert_not_called()

    def test_missing_feature_raises_value_error(self):
        with self.assertRaises(ValueError):
            checklist.add_item("no-such-feature", "Title", "x", root=self.root)

    def test_uses_slug_and_writes_max_plus_one(self):
        self._write("# Checklist\n\n- [ ] FF-2 old\n- [x] FF-5 done\n- [ ] loose line without id\n")
        new_id = checklist.add_item(self.slug, "Add me", "details", root=self.root)
        self.assertEqual(new_id, "FF-6")
        text = self._read()
        self.assertIn("- [ ] FF-6 Add me", text)
        self.assertIn("  details", text)

    def test_writes_history_copy(self):
        self._write("# Checklist\n\n- [ ] FF-1 first\n")
        checklist.add_item(self.slug, "Second", "", root=self.root)
        hist = self.root / self.slug / ".history"
        self.assertTrue(hist.is_dir() and any(hist.iterdir()))


class RouteTests(unittest.TestCase):
    """Tests for the POST /api/features/<slug>/checklist/items route (server/app.py)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        from server.app import create_app
        self.app = create_app(self.root)
        self.slug = store.create_feature("Demo feature", "req", self.root)
        store.write_file(self.slug, "checklist.md", "# Checklist\n\n- [ ] FF-1 existing\n- [ ] FF-2 another\n", self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _original_text(self):
        return store.read_file(self.slug, "checklist.md", self.root)

    def test_no_deps_returns_201(self):
        with self.app.test_client() as client:
            resp = client.post(f"/api/features/{self.slug}/checklist/items", json={"title": "No deps"})
            self.assertEqual(resp.status_code, 201)
            data = resp.get_json()
            self.assertIn("id", data)
            self.assertEqual(data["id"], "FF-3")

    def test_string_deps_stores_both(self):
        with self.app.test_client() as client:
            resp = client.post(f"/api/features/{self.slug}/checklist/items", json={"title": "String deps", "deps": "FF-1, FF-2"})
            self.assertEqual(resp.status_code, 201)
            text = store.read_file(self.slug, "checklist.md", self.root)
            self.assertIn("FF-1", text)
            self.assertIn("FF-2", text)

    def test_list_deps_stores_both(self):
        with self.app.test_client() as client:
            resp = client.post(f"/api/features/{self.slug}/checklist/items", json={"title": "List deps", "deps": ["FF-1", "FF-2"]})
            self.assertEqual(resp.status_code, 201)
            text = store.read_file(self.slug, "checklist.md", self.root)
            self.assertIn("FF-1", text)
            self.assertIn("FF-2", text)

    def test_success_never_500(self):
        """Successful add must return 201, not 500."""
        with self.app.test_client() as client:
            resp = client.post(f"/api/features/{self.slug}/checklist/items", json={"title": "Valid item", "deps": "FF-1"})
            self.assertNotEqual(resp.status_code, 500)
            self.assertEqual(resp.status_code, 201)

    def test_unknown_dep_returns_400_and_file_unchanged(self):
        """Unknown dep must return 400 and leave checklist.md byte-identical."""
        original = self._original_text()
        with self.app.test_client() as client:
            resp = client.post(f"/api/features/{self.slug}/checklist/items", json={"title": "Bad dep", "deps": "FF-999"})
            self.assertEqual(resp.status_code, 400)
            data = resp.get_json()
            self.assertIn("error", data)
            self.assertIn("FF-999", data["error"])
            self.assertEqual(store.read_file(self.slug, "checklist.md", self.root), original)


ADD_FIXTURE = """# Checklist: Fixture

- [x] FF-1 Scaffold <!-- task: adhoc-1 premium: true cloud: false deps: filed: 2026-11-13 manual: true merged: abc1234 -->
- [ ] FF-2 Second <!-- premium: true cloud: false deps: FF-1 -->
  Full text of the second item.
  Acceptance: it works.
- [ ] FF-3 Third <!-- deps: FF-2 -->
- [ ] FF-4 Fourth <!-- deps: FF-3 -->
"""


class AddOpRefusalAndUnknownKeyTests(unittest.TestCase):
    def run_ops(self, *ops):
        entries = checklist.parse(ADD_FIXTURE)
        results = checklist._run(entries, list(ops), None)
        return entries, results

    def test_add_with_id_and_piece_is_refused_and_adds_nothing(self):
        before = len(checklist.items(checklist.parse(ADD_FIXTURE)))
        entries, results = self.run_ops({"op": "add", "id": "FF-2", "piece": "3c", "title": "New piece"})
        self.assertEqual(results[0]["ok"], False)
        self.assertIn("must not carry an id", results[0]["summary"])
        self.assertEqual(len(checklist.items(entries)), before)

    def test_add_with_id_only_is_refused(self):
        """Add op with id should be refused with a clear message."""
        _, results = self.run_ops({"op": "add", "id": "FF-2", "title": "New item", "body": "Failure states: none (test)"})
        self.assertEqual(results[0]["ok"], False)
        self.assertIn("must not carry an id", results[0]["summary"])
        self.assertNotIn("use change with pieces", results[0]["summary"])

    def test_add_with_pieces_is_refused(self):
        """Add op with non-empty pieces should be refused with a clear message."""
        _, results = self.run_ops({"op": "add", "title": "New item", "body": "Failure states: none (test)", "pieces": [{"title": "task 1"}]})
        self.assertEqual(results[0]["ok"], False)
        self.assertIn("must not carry pieces", results[0]["summary"])
        self.assertNotIn("use change with pieces", results[0]["summary"])

    def test_add_with_empty_pieces_is_accepted(self):
        """Add op with empty pieces list should be accepted."""
        entries, results = self.run_ops({"op": "add", "title": "New item", "body": "Failure states: none (test)", "pieces": []})
        self.assertTrue(results[0]["ok"])
        self.assertEqual(len(checklist.items(entries)), len(checklist.items(checklist.parse(ADD_FIXTURE))) + 1)

    def test_add_with_piece_singular_is_refused(self):
        """Add op with 'piece' (singular) should be refused with a clear message."""
        _, results = self.run_ops({"op": "add", "title": "New item", "body": "Failure states: none (test)", "piece": "3c"})
        self.assertEqual(results[0]["ok"], False)
        self.assertIn("'piece' key", results[0]["summary"])
        self.assertIn("'pieces'", results[0]["summary"])

    def test_unknown_key_is_named_in_summary_and_leaves_ok_unchanged(self):
        _, plain = self.run_ops({"op": "add", "title": "Plain", "body": "Body.\nFailure states: none (test)"})
        _, results = self.run_ops({"op": "add", "title": "Plain", "body": "Body.\nFailure states: none (test)", "bogus": 1})
        self.assertEqual(results[0]["ok"], plain[0]["ok"])
        self.assertTrue(plain[0]["ok"])
        self.assertTrue(results[0]["ok"])
        self.assertIn("bogus", results[0]["summary"])

    def test_plain_add_creates_exactly_one_new_item(self):
        before = len(checklist.items(checklist.parse(ADD_FIXTURE)))
        entries, results = self.run_ops({"op": "add", "title": "Plain", "body": "Body.\nFailure states: none (test)"})
        self.assertTrue(results[0]["ok"])
        self.assertEqual(len(checklist.items(entries)), before + 1)


if __name__ == "__main__":
    unittest.main()
