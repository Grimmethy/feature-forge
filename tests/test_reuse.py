"""P-14 in the Grill: before proposing a new entry the Grill looks at the existing entries and open tasks; when the closest
entry covers most of the request, the recommended answer is 'add as items to entry X'. Plain unittest, standard library only;
the chat plugin and the model choice are stand-ins and no test reaches a model or a service."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, grill, principles, reuse, store

EXISTING_TITLE = "Dashboard shows waiting and failed counts"
EXISTING_REQUEST = ("The dashboard shows how many tasks are waiting and how many failed, with since when, at 375 px, "
                    "on the phone layout, so a person can see what is stuck.")
SIMILAR_REQUEST = "Show how many tasks are waiting and how many failed on the dashboard, with since when, on the phone."
UNRELATED_REQUEST = "Generate coloring book pages from a story outline with a local image model."


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.root.mkdir()
        self.existing = store.create_feature(EXISTING_TITLE, EXISTING_REQUEST, self.root)
        self.other = store.create_feature("Coloring book generator", "Make coloring book pages from a story.", self.root)
        for target, name, value in ((principles, "index_path", lambda: self.tmp / "none-index.md"),
                                    (principles, "skill_path", lambda: self.tmp / "none-skill.md")):
            saved = getattr(target, name)
            setattr(target, name, value)
            self.addCleanup(setattr, target, name, saved)
        for fn, val in (("gather", {}), ("choose", {"provider": "local", "model": "m", "reason": "stub"})):
            p = mock.patch.object(grill.grill_model, fn, return_value=val)
            p.start()
            self.addCleanup(p.stop)
        guard = mock.patch.object(filing, "list_open_tasks", side_effect=AssertionError("no repo known: no task lookup expected"))
        guard.start()
        self.addCleanup(guard.stop)


class RecommendTests(Base):
    def test_a_request_matching_an_existing_entry_recommends_adding_items_to_that_entry(self):
        got = reuse.recommend("Waiting counts", SIMILAR_REQUEST, self.root)
        self.assertEqual(got["action"], "add-to-entry")
        self.assertEqual(got["entry"]["slug"], self.existing)
        self.assertIn(f"add as items to entry `{self.existing}`", got["text"])
        self.assertIn(EXISTING_TITLE, got["text"])

    def test_an_unrelated_request_recommends_a_new_entry_and_names_nothing_to_add_to(self):
        got = reuse.recommend("Story pages", UNRELATED_REQUEST, self.root)
        self.assertEqual(got["action"], "new")
        self.assertNotIn("add as items to entry", got["text"])
        self.assertNotIn(self.existing, got["text"])
        self.assertNotIn(EXISTING_TITLE, got["text"])

    def test_sharing_only_a_few_words_is_not_covering_most_of_the_request(self):
        got = reuse.recommend("Counts", "dashboard counts plus a long list of other unrelated new wishes for printing stickers "
                              "on a label machine from a spreadsheet of orders", self.root)
        self.assertEqual(got["action"], "new")
        self.assertIsNotNone(got["entry"])

    def test_the_entry_being_grilled_is_never_its_own_match(self):
        got = reuse.recommend(EXISTING_TITLE, EXISTING_REQUEST, self.root, exclude_slug=self.existing)
        self.assertEqual(got["action"], "new")

    def test_a_named_slug_is_left_out_even_when_its_title_differs(self):
        own = store.create_feature("Waiting counts", SIMILAR_REQUEST, self.root)
        self.assertEqual(reuse.recommend("Counts of waiting", SIMILAR_REQUEST, self.root)["entry"]["slug"], own)
        self.assertEqual(reuse.recommend("Counts of waiting", SIMILAR_REQUEST, self.root, exclude_slug=own)["entry"]["slug"], self.existing)

    def test_the_repo_line_does_not_count_as_request_words(self):
        words = reuse.request_words("T", "Repo: feature-forge\nwaiting failed")
        self.assertEqual(words, {"t", "waiting", "failed"})

    def test_open_tasks_whose_title_is_mostly_the_request_are_named_for_extending(self):
        tasks = [{"id": "adhoc-waiting-failed-counts-1", "title": "Show waiting and failed counts on the dashboard", "state": "adhoc"},
                 {"id": "adhoc-other-2", "title": "Rotate the log files nightly", "state": "pending"}]
        got = reuse.recommend("Waiting counts", SIMILAR_REQUEST, self.root, tasks=tasks)
        self.assertEqual([t["id"] for t in got["tasks"]], ["adhoc-waiting-failed-counts-1"])
        self.assertIn("adhoc-waiting-failed-counts-1", got["text"])
        self.assertNotIn("adhoc-other-2", got["text"])

    def test_a_known_repo_reads_its_open_tasks_through_filing(self):
        with mock.patch.object(filing, "list_open_tasks", return_value=[]) as lot:
            reuse.recommend("Waiting counts", SIMILAR_REQUEST, self.root, repo="feature-forge")
        lot.assert_called_once_with("feature-forge")


class SeedTests(Base):
    def seed(self, title, request, **kw):
        slug = store.create_feature(title, request, self.root)
        return slug, grill.build_seed(slug, self.root, self.tmp / "norepos", self.tmp / "no-protocol.md", **kw)[0]

    def test_the_seed_of_a_request_matching_an_entry_recommends_adding_to_that_entry(self):
        _, seed = self.seed("Waiting counts", SIMILAR_REQUEST)
        self.assertIn("reuse before building (P-14)", seed)
        self.assertIn(f"add as items to entry `{self.existing}`", seed)

    def test_the_seed_of_an_unrelated_request_does_not(self):
        _, seed = self.seed("Story pages", UNRELATED_REQUEST)
        self.assertIn("reuse before building (P-14)", seed)
        self.assertNotIn(EXISTING_TITLE, seed)
        self.assertNotIn(f"entry `{self.existing}`", seed)

    def test_an_item_grill_seed_has_no_reuse_section(self):
        slug = store.create_feature("Waiting counts", SIMILAR_REQUEST, self.root)
        store.write_file(slug, "checklist.md", "# Checklist: Waiting counts\n\n- [ ] FF-1 First <!-- deps: -->\n  Body.\n", self.root)
        seed = grill.build_seed(slug, self.root, self.tmp / "norepos", self.tmp / "no-protocol.md", node="FF-1")[0]
        self.assertNotIn("reuse before building", seed)

    def test_the_seed_asks_for_failure_states_for_each_item(self):
        _, seed = self.seed("Story pages", UNRELATED_REQUEST)
        self.assertIn(grill.FAILURE_STATES_RULE, seed)


if __name__ == "__main__":
    unittest.main()
