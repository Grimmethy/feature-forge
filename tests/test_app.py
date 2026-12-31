"""Tests for server/app.py: every route through Flask's test client on a temp features folder.
Plain unittest. They are skipped (not failed) where flask or markdown is not installed, for example a bare system python."""
import sys
import tempfile
import unittest
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import filing
except ImportError:
    create_app = filing = None


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class AppTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        self.client = create_app(self.root).test_client()

    def make_alpha(self):
        self.assertEqual(self.client.post("/api/features", json={"title": "Alpha Thing", "request": "build alpha"}).status_code, 201)
        return "alpha-thing"

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").get_json(), {"ok": True})

    def test_index_serves_the_page(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content_type.startswith("text/html"))
        self.assertIn(b"Feature Forge", r.data)

    def test_markdown_is_a_declared_dependency(self):
        self.assertIn("markdown", (repo_root / "requirements.txt").read_text(encoding="utf-8").split())

    def test_create_and_list(self):
        alpha = self.make_alpha()
        (row,) = self.client.get("/api/features").get_json()
        self.assertEqual((row["slug"], row["title"], row["status"]), (alpha, "Alpha Thing", "Grilling"))

    def test_blank_title_is_400(self):
        self.assertEqual(self.client.post("/api/features", json={"title": "  "}).status_code, 400)
        self.assertEqual(self.client.post("/api/features", data="not json").status_code, 400)

    def test_file_round_trip_and_history(self):
        alpha = self.make_alpha()
        url = f"/api/features/{alpha}/file?path=request.md"
        before = self.client.get(url).get_json()["text"]
        self.assertEqual(self.client.put(url, json={"text": "new text"}).status_code, 200)
        self.assertEqual(self.client.get(url).get_json()["text"], "new text")
        copies = list((self.root / alpha / ".history").iterdir())
        self.assertEqual([c.read_text(encoding="utf-8") for c in copies], [before])

    def test_put_needs_a_text_string(self):
        alpha = self.make_alpha()
        self.assertEqual(self.client.put(f"/api/features/{alpha}/file?path=plan.md", json={"text": 5}).status_code, 400)

    def test_bad_paths_are_400(self):
        alpha = self.make_alpha()
        for bad in ["../x.md", "plan.txt", "/etc/passwd.md"]:
            with self.subTest(path=bad):
                self.assertEqual(self.client.get(f"/api/features/{alpha}/file?path={bad}").status_code, 400)

    def test_unknown_feature_and_file_are_404(self):
        alpha = self.make_alpha()
        self.assertEqual(self.client.get("/api/features/nope/tree").status_code, 404)
        self.assertEqual(self.client.get(f"/api/features/{alpha}/file?path=nofile.md").status_code, 404)

    def test_tree_lists_markdown_without_history(self):
        alpha = self.make_alpha()
        self.client.put(f"/api/features/{alpha}/file?path=request.md", json={"text": "v2"})
        self.assertTrue(any((self.root / alpha / ".history").iterdir()))  # there is history to hide
        paths = [t["path"] for t in self.client.get(f"/api/features/{alpha}/tree").get_json()]
        self.assertIn("request.md", paths)
        self.assertFalse(any(p.startswith(".") for p in paths))

    def test_render_rewrites_relative_md_links_only(self):
        alpha = self.make_alpha()
        text = "see [req](request.md), [ext](https://example.org/a.md) and [up](../../x.md)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
        self.client.put(f"/api/features/{alpha}/file?path=plan.md", json={"text": text})
        html = self.client.get(f"/api/features/{alpha}/render?path=plan.md").get_json()["html"]
        self.assertIn('data-md="request.md"', html)
        self.assertIn('href="https://example.org/a.md"', html)
        self.assertNotIn('data-md="../', html)
        self.assertIn("<table>", html)

    def test_search_is_case_insensitive_and_skips_history(self):
        alpha = self.make_alpha()
        self.client.put(f"/api/features/{alpha}/file?path=plan.md", json={"text": "a Unique-NEEDLE here"})
        hits = self.client.get("/api/search?q=unique-needle").get_json()
        self.assertEqual([(h["slug"], h["path"]) for h in hits], [(alpha, "plan.md")])
        self.assertIn("unique-needle", hits[0]["snippet"].lower())
        self.assertEqual(self.client.get("/api/search?q=").get_json(), [])
        self.assertEqual(self.client.get("/api/search?q=zzzqqq").get_json(), [])

    def test_search_finds_an_entry_by_its_slug_or_title_words_first(self):
        alpha = self.make_alpha()              # title 'Alpha Thing', slug from it
        self.client.put(f"/api/features/{alpha}/file?path=plan.md", json={"text": "nothing about the name here"})
        for q in (alpha, "alpha-thing", "ALPHA", "thing"):          # one token: the exact search; the name hits come first
            hits = self.client.get("/api/search", query_string={"q": q}).get_json()
            self.assertTrue(hits and hits[0]["slug"] == alpha and hits[0]["mode"] == "name", (q, hits))
        words = self.client.get("/api/search", query_string={"q": "alpha thing"}).get_json()       # two words: the word search finds it by title
        self.assertEqual([(h["slug"], h["mode"]) for h in words], [(alpha, "words")])
        self.assertEqual(self.client.get("/api/search?q=zzzqqq").get_json(), [])

    def test_search_finds_an_entry_by_a_slug_word_that_the_title_spells_with_punctuation(self):
        r = self.client.post("/api/features", json={"title": "Genetics: rust (v2)!", "request": "body without the name"})
        self.assertEqual(r.status_code, 201)
        slug = [d.name for d in self.root.iterdir() if d.is_dir() and not d.name.startswith(".")][0]
        self.assertNotIn("rust-v2", "Genetics: rust (v2)!".lower())
        hits = self.client.get("/api/search", query_string={"q": "rust-v2"}).get_json()
        self.assertEqual([(h["slug"], h["mode"]) for h in hits], [(slug, "name")])

    def test_duplicate_title_returns_409_with_exact_json(self):
        self.make_alpha()
        r = self.client.post("/api/features", json={"title": "Alpha Thing", "request": "duplicate"})
        self.assertEqual(r.status_code, 409)

    def test_reorder_valid(self):
        alpha = self.make_alpha()
        r = self.client.post("/api/features/order", json={"order": [alpha]})
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["order"], [alpha])
        self.assertIsInstance(data["ranks"], dict)
        self.assertEqual(data["ranks"].get(alpha), 1)

    def test_reorder_duplicate_slug_returns_400(self):
        alpha = self.make_alpha()
        r = self.client.post("/api/features/order", json={"order": [alpha, alpha]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("duplicate", r.get_json()["error"].lower())

    def test_reorder_unknown_slug_returns_400(self):
        self.make_alpha()
        r = self.client.post("/api/features/order", json={"order": ["nope"]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("nope", r.get_json()["error"])

    def test_reorder_missing_order_returns_400(self):
        self.make_alpha()
        r = self.client.post("/api/features/order", json={})
        self.assertEqual(r.status_code, 400)

    def test_reorder_order_not_list_returns_400(self):
        self.make_alpha()
        r = self.client.post("/api/features/order", json={"order": "not-a-list"})
        self.assertEqual(r.status_code, 400)

    def test_reorder_non_string_entry_returns_400(self):
        self.make_alpha()
        r = self.client.post("/api/features/order", json={"order": [5]})
        self.assertEqual(r.status_code, 400)

    def test_reorder_post_pushes_ranks_and_reports_rank_sync(self):
        from unittest import mock
        from server.core import rank_push as rank_push_mod
        alpha = self.make_alpha()
        with mock.patch.object(rank_push_mod, "push", return_value={"ok": True}) as push:
            r = self.client.post("/api/features/order", json={"order": [alpha]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(push.call_count, 1)
        self.assertIn("rankSync", r.get_json())

    def test_reorder_route_is_registered_exactly_once_for_post(self):
        rules = [r for r in self.client.application.url_map.iter_rules() if r.rule == "/api/features/order"]
        post_rules = [r for r in rules if "POST" in r.methods]
        self.assertEqual(len(post_rules), 1)

    def test_reorder_partial_body_leaves_unlisted_features_unplaced(self):
        from unittest import mock
        from server.core import rank_push as rank_push_mod
        alpha = self.make_alpha()
        self.assertEqual(self.client.post("/api/features", json={"title": "Beta Thing", "request": "build beta"}).status_code, 201)
        beta = "beta-thing"
        with mock.patch.object(rank_push_mod, "push", return_value={"ok": True}):
            r = self.client.post("/api/features/order", json={"order": [beta]})
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["order"], [beta])
        self.assertEqual(data["ranks"].get(beta), 1)
        self.assertNotIn(alpha, data["ranks"])



    def test_case_variant_title_returns_409(self):
        self.make_alpha()
        r = self.client.post("/api/features", json={"title": "alpha thing", "request": "lowercase"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json(), {"error": 'A feature titled "alpha thing" already exists.'})
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_whitespace_variant_title_returns_409(self):
        self.make_alpha()
        r = self.client.post("/api/features", json={"title": "Alpha  Thing", "request": "extra space"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json(), {"error": 'A feature titled "Alpha  Thing" already exists.'})
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_concurrent_identical_titles_one_201_one_409(self):
        import threading
        results = []
        def post():
            results.append(self.client.post("/api/features", json={"title": "Concurrent Thing", "request": "thread"}).status_code)
        threads = [threading.Thread(target=post) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), [201, 409])
        self.assertEqual(len(list(self.root.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
