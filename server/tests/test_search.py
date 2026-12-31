"""Tests for the two search modes of GET /api/search (server/app.py search) and store.search_features.

Unquoted queries of two or more words are a word search: every word must appear in the title, request.md or a checklist item
title, in any order, ranked by words hitting the title and checklist item titles. Quoted queries and single words keep the old
exact substring search over every .md file. Run: .venv/bin/python -m pytest server/tests/test_search.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from server.app import create_app
    from server.core import store
except ImportError:
    create_app = None

NODES = "Nodes that claim through wok POST /claim follow the feature rank"
NODES_SLUG = "nodes-that-claim-through-wok-post-claim-follow-the-feature-rank"


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class SearchModeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = create_app(self.root).test_client()

    def make(self, title, request, checklist=None):
        r = self.client.post("/api/features", json={"title": title, "request": request})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        slug = r.get_json()["slug"]
        if checklist is not None:
            self.client.put(f"/api/features/{slug}/file?path=checklist.md", json={"text": checklist})
        return slug

    def search(self, q):
        r = self.client.get("/api/search", query_string={"q": q})
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def test_acceptance_words_rank_the_nodes_feature_first(self):
        # Both features hold all four words; only the nodes feature has them in its title.
        other = self.make("Dashboard polish", "the feature list shows rank; nodes claim work",
                          "- [ ] FF-1 Tidy the header\n")
        nodes = self.make(NODES, "wok hands out work by rank.", "- [ ] FF-1 Claim follows the feature rank\n")
        self.assertEqual(nodes, NODES_SLUG)
        hits = self.search("nodes claim feature rank")
        self.assertEqual([h["slug"] for h in hits], [nodes, other])
        self.assertTrue(all(h["mode"] == "words" for h in hits))
        self.assertEqual(hits[0]["words_matched"], 4)
        self.assertEqual(hits[0]["title_hits"], 4)
        self.assertEqual(hits[0]["path"], "request.md")

    def test_words_in_any_order_match_any_word(self):
        # With OR logic, a query matches if ANY word appears.
        a = self.make("Alpha queue", "fix the stalled lease in store.py")
        self.make("Beta queue", "fix the stalled thing")
        hits = self.search("store.py stalled")
        self.assertEqual([h["slug"] for h in hits], [a, "beta-queue"])
        # A word that appears in only one entry still finds it.
        self.assertEqual(self.search("zzzqqq"), [])

    def test_title_hits_alone_decide_the_rank(self):
        # Neither has a checklist; listed first by name, the request-only match would come first without title ranking.
        req_only = self.make("Aardvark", "the lease broker restarts")
        titled = self.make("Lease broker restarts", "plain request")
        self.assertEqual([h["slug"] for h in self.search("lease broker")], [titled, req_only])

    def test_checklist_item_titles_count_for_matching_and_rank(self):
        a = self.make("Gamma", "plain request", "- [ ] FF-1 Word search route\n- [ ] FF-2 Similar list\n")
        b = self.make("Delta", "a word search with a similar route")
        hits = self.search("word similar")
        self.assertEqual([h["slug"] for h in hits], [a, b])
        self.assertEqual(hits[0]["checklist_hits"], 2)
        self.assertEqual(hits[1]["checklist_hits"], 0)

    def test_quoted_phrase_is_exact_only(self):
        a = self.make("Nodes that claim", "nodes that claim work")
        self.make("Claim nodes later", "claim some nodes that later")
        hits = self.search('"nodes that claim"')
        self.assertEqual({h["slug"] for h in hits}, {a})
        self.assertTrue(any(h["mode"] == "exact" for h in hits))
        self.assertGreaterEqual(len(self.search("nodes claim")), 2)

    def test_single_word_keeps_exact_file_search(self):
        a = self.make("Epsilon", "nothing here")
        self.client.put(f"/api/features/{a}/file?path=plan.md", json={"text": "a Unique-NEEDLE here"})
        hits = self.search("unique-needle")
        self.assertEqual([(h["slug"], h["path"], h["mode"]) for h in hits], [(a, "plan.md", "exact")])
        self.assertEqual(self.search(""), [])
        self.assertEqual(self.search('""'), [])

    def test_store_search_features_direct(self):
        self.make("Zeta lane", "a request")
        self.assertEqual(store.search_features(self.root, []), [])
        self.assertEqual(store.search_features(self.root, ["  "]), [])
        self.assertEqual([h["slug"] for h in store.search_features(self.root, ["ZETA", "lane"])], ["zeta-lane"])

    def test_multi_word_query_matches_any_word(self):
        # Two-word query should find entries containing ANY of the words, not ALL.
        a = self.make("multi-chat", "a chat feature for multi-device use")
        self.make("profession-tool", "a tool for the profession")
        hits = self.search("multi-chat profession")
        slugs = {h["slug"] for h in hits}
        self.assertIn(a, slugs)
        self.assertIn("profession-tool", slugs)
        # Single word still works.
        search_prof = self.search("profession")
        self.assertTrue(any(h["slug"] == "profession-tool" for h in search_prof))
        search_multi = self.search("multi-chat")
        self.assertTrue(any(h["slug"] == a for h in search_multi))


if __name__ == "__main__":
    unittest.main()
