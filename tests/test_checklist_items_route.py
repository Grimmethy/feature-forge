"""Tests for the checklist items add route (POST /api/features/<slug>/checklist/items) in server/app.py
through Flask's test client. Plain unittest; skipped where flask or markdown is not installed.
Each test gets its own temp feature directory so no real checklist file is touched."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
_skip_reason = "flask and markdown are not installed"
try:
    from server import app as appmod
    from server.core import checklist, grill, store
except ImportError as _e:
    _missing = getattr(_e, "name", None)
    if _missing in ("flask", "markdown") or (_missing and _missing.startswith("flask.")):
        appmod = None
        _skip_reason = f"{_missing} is not installed"
    else:
        raise


EMPTY_CHECKLIST = "# Checklist: Thing\n"


class FakeChat:
    def __init__(self):
        self.transcript, self.fail = [], False

    def __call__(self, req, timeout=None):
        path = "/" + req.full_url.split("://", 1)[1].split("/", 1)[1]
        if path == "/api/chat/new":
            return io.BytesIO(json.dumps({"id": "chat-1-abc"}).encode())
        if req.get_method() == "GET":
            return io.BytesIO(json.dumps({"transcript": self.transcript}).encode())
        return io.BytesIO(b"{}")


@unittest.skipIf(appmod is None, _skip_reason)
class ChecklistItemsRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fake = FakeChat()
        saved = grill._urlopen
        grill._urlopen = self.fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", saved))
        self.client = appmod.create_app(self.root).test_client()
        self.slug = store.create_feature("Thing", "x", self.root)
        store.write_file(self.slug, "checklist.md", EMPTY_CHECKLIST, self.root)

    def url(self):
        return f"/api/features/{self.slug}/checklist/items"

    def text(self):
        return store.read_file(self.slug, "checklist.md", self.root)

    def test_valid_post_returns_201_with_id_and_stores_item(self):
        r = self.client.post(self.url(), json={"title": "FF-4 New", "body": "done"})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertIn("id", r.get_json())
        # a leading item number in the title is dropped (proposal_titles.normalise_title); the server assigns the real id
        self.assertEqual(r.get_json()["id"], "FF-1")
        self.assertIn("FF-1 New", self.text())
        self.assertNotIn("FF-4", self.text())
        self.assertIn("done", self.text())

    def test_premium_and_deps_are_stored_as_named_fields(self):
        store.write_file(self.slug, "checklist.md",
                         "# Checklist: Thing\n\n- [ ] FF-1 Existing <!-- deps: -->\n", self.root)
        r = self.client.post(self.url(), json={
            "title": "FF-4 Premium",
            "body": "x",
            "premium": True,
            "deps": ["FF-1"],
        })
        self.assertEqual(r.status_code, 201, r.get_json())
        new_id = r.get_json()["id"]
        self.assertIn("premium: true", self.text())
        self.assertIn("deps: FF-1", self.text())
        entries = checklist.parse(self.text())
        new_item = next(e for e in checklist.items(entries) if e["id"] == new_id)
        self.assertTrue(new_item["meta"]["premium"])
        self.assertEqual(new_item["meta"]["deps"], "FF-1")

    def three_items(self):
        store.write_file(self.slug, "checklist.md",
                         "# Checklist: Thing\n\n- [ ] FF-1 One <!-- deps: -->\n- [ ] FF-2 Two <!-- deps: -->\n- [ ] FF-3 Three <!-- deps: -->\n", self.root)

    def deps_of(self, new_id):
        return next(e for e in checklist.items(checklist.parse(self.text())) if e["id"] == new_id)["meta"]["deps"]

    def test_deps_typed_as_text_are_stored_whole_as_the_form_sends_them(self):
        """The Add item form sends one text field. 'FF-1' used to become F, F, -, 1."""
        self.three_items()
        for typed, stored in (("FF-1", "FF-1"), ("FF-1, FF-3", "FF-1,FF-3"), ("  FF-2   FF-3 ", "FF-2,FF-3"), ("FF-3,FF-1,", "FF-3,FF-1")):
            r = self.client.post(self.url(), json={"title": "Typed " + typed.strip(), "body": "x", "deps": typed})
            self.assertEqual(r.status_code, 201, (typed, r.get_json()))
            self.assertEqual(self.deps_of(r.get_json()["id"]), stored, typed)

    def test_no_deps_an_empty_text_and_null_all_mean_no_dependency(self):
        self.three_items()
        for body in ({}, {"deps": ""}, {"deps": "   "}, {"deps": None}, {"deps": []}):
            r = self.client.post(self.url(), json=dict({"title": "No deps", "body": "x"}, **body))
            self.assertEqual(r.status_code, 201, (body, r.get_json()))
            self.assertEqual(self.deps_of(r.get_json()["id"]), "", body)

    def test_an_unknown_or_malformed_dependency_is_a_400_that_names_it_and_writes_nothing(self):
        self.three_items()
        before = self.text()
        for deps, word in (("FF-9", "FF-9"), ("FF-1, nonsense", "nonsense"), (["FF-1", 7], "7"), ({"a": 1}, "list of strings"), (5, "list of strings")):
            r = self.client.post(self.url(), json={"title": "Bad", "body": "x", "deps": deps})
            self.assertEqual(r.status_code, 400, (deps, r.get_json()))
            self.assertIn(word, r.get_json()["error"], deps)
            self.assertEqual(self.text(), before, deps)

    def test_bad_premium_returns_400_and_names_premium(self):
        r = self.client.post(self.url(), json={"title": "FF-4 Bad", "premium": "maybe"})
        self.assertEqual(r.status_code, 400)
        body = r.get_json()
        self.assertIn("error", body)
        self.assertIn("premium", body["error"])

    def test_unknown_feature_returns_404_with_error_message(self):
        r = self.client.post("/api/features/nope/checklist/items", json={"title": "FF-4 Bad"})
        self.assertEqual(r.status_code, 404)
        body = r.get_json()
        self.assertIn("error", body)
        self.assertTrue(body["error"], "error body should not be empty")

    def test_blank_title_returns_400(self):
        r = self.client.post(self.url(), json={"title": "  "})
        self.assertEqual(r.status_code, 400)
        body = r.get_json()
        self.assertIn("error", body)
        self.assertIn("title", body["error"])


if __name__ == "__main__":
    unittest.main()
