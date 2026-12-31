"""Tests for server/core/store.py: creation, safe paths, history copies, checklist parsing and status derivation.
Plain unittest (standard library only), so they run with `python3 -m unittest` as well as under pytest."""
import sys
import tempfile
import json
import os
from unittest import mock
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import store

seven_unfiled = "# Checklist: Fixture\n\n" + "".join(f"- [ ] FF-{i} Item {i} <!-- deps: -->\n" for i in range(1, 8))


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_create_feature_scaffolds_four_files(self):
        slug = store.create_feature("My Feature!", "do the thing", self.root)
        self.assertEqual(slug, "my-feature")
        for name in store.FILES:
            self.assertTrue((self.root / slug / name).is_file(), name)
        self.assertIn("do the thing", store.read_file(slug, "request.md", self.root))

    def test_duplicate_title_refused(self):
        """Exact same title, exact same slug: second call raises DuplicateFeatureError."""
        store.create_feature("Same", "first", self.root)
        with self.assertRaises(store.DuplicateFeatureError):
            store.create_feature("Same", "second", self.root)
        # Only one feature directory should exist on disk.
        self.assertEqual(len([d for d in self.root.iterdir() if d.is_dir()]), 1)

    def test_duplicate_title_case_and_whitespace_variants_refused(self):
        """Case and leading/trailing whitespace variants slug to the same thing and normalize to the same heading."""
        store.create_feature("Same", "first", self.root)
        for variant in ("SAME", "same", "  Same  ", "Same\t"):
            with self.subTest(variant=variant):
                with self.assertRaises(store.DuplicateFeatureError):
                    store.create_feature(variant, "duplicate", self.root)
        self.assertEqual(len([d for d in self.root.iterdir() if d.is_dir()]), 1)

    def test_slug_equivalent_title_refused(self):
        """Titles that slugify to the same slug are refused even if their normalized headings differ."""
        store.create_feature("My Feature!", "first", self.root)
        # "my-feature" is the slug for both; the second must refuse.
        with self.assertRaises(store.DuplicateFeatureError):
            store.create_feature("my-feature", "second", self.root)
        with self.assertRaises(store.DuplicateFeatureError):
            store.create_feature("MY FEATURE!", "third", self.root)
        self.assertEqual(len([d for d in self.root.iterdir() if d.is_dir()]), 1)

    def test_different_title_still_creates_entry(self):
        """A genuinely different title is not refused — negative control."""
        slug_a = store.create_feature("Alpha", "x", self.root)
        slug_b = store.create_feature("Beta", "x", self.root)
        self.assertNotEqual(slug_a, slug_b)
        self.assertTrue((self.root / slug_a).is_dir())
        self.assertTrue((self.root / slug_b).is_dir())

    def test_concurrent_duplicate_titles_one_succeeds(self):
        """Two threads racing the same title must produce exactly one success and one DuplicateFeatureError."""
        import threading

        results = []  # list of (slug-or-None, exception-or-None)

        def attempt(title, idx):
            try:
                slug = store.create_feature(title, f"thread-{idx}", self.root)
                results.append((slug, None))
            except store.DuplicateFeatureError as e:
                results.append((None, e))

        t1 = threading.Thread(target=attempt, args=("Race", 1))
        t2 = threading.Thread(target=attempt, args=("Race", 2))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        successes = [r for r in results if r[1] is None]
        failures = [r for r in results if r[1] is not None]
        self.assertEqual(len(successes), 1, f"expected exactly one success, got {successes}")
        self.assertEqual(len(failures), 1, f"expected exactly one DuplicateFeatureError, got {failures}")
        self.assertIsInstance(failures[0][1], store.DuplicateFeatureError)
        self.assertEqual(len([d for d in self.root.iterdir() if d.is_dir()]), 1)



    def test_a_create_that_loses_the_race_after_its_scan_is_a_duplicate_and_the_winners_folder_is_untouched(self):
        """Deterministic form of the race: the scan sees no feature, then the folder is there when mkdir runs."""
        from unittest import mock
        won = store.create_feature("Race", "the winner", self.root)
        real_iterdir = Path.iterdir
        with mock.patch.object(Path, "iterdir", lambda p: iter(()) if p == self.root else real_iterdir(p)):   # the loser's scan saw nothing
            with self.assertRaises(store.DuplicateFeatureError) as cm:
                store.create_feature("Race", "the loser", self.root)
        self.assertEqual(cm.exception.title, "Race")
        self.assertIn("the winner", store.read_file(won, "request.md", self.root))
        self.assertEqual([d.name for d in self.root.iterdir() if d.is_dir()], ["race"])

    def test_blank_title_is_refused(self):
        with self.assertRaises(store.StoreError):
            store.create_feature("   ", "x", self.root)

    def test_unsafe_paths_are_rejected(self):
        slug = store.create_feature("Safe", "x", self.root)
        for bad in ["../x.md", "/etc/passwd.md", "plan.txt", "../../plan.md", "sub/../../../x.md", ""]:
            with self.subTest(path=bad):
                with self.assertRaises(store.StoreError):
                    store.write_file(slug, bad, "nope", self.root)
                with self.assertRaises(store.StoreError):
                    store.read_file(slug, bad, self.root)

    def test_bad_slug_and_unknown_feature(self):
        with self.assertRaises(store.StoreError):
            store.read_file("../etc", "plan.md", self.root)
        with self.assertRaisesRegex(store.StoreError, "no such"):
            store.read_file("missing", "plan.md", self.root)

    def test_missing_file_is_no_such(self):
        slug = store.create_feature("Gap", "x", self.root)
        with self.assertRaisesRegex(store.StoreError, "no such"):
            store.read_file(slug, "nofile.md", self.root)

    def test_overwrite_keeps_a_history_copy(self):
        slug = store.create_feature("Hist", "x", self.root)
        before = store.read_file(slug, "request.md", self.root)
        store.write_file(slug, "request.md", "version two", self.root)
        copies = list((self.root / slug / ".history").iterdir())
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_text(encoding="utf-8"), before)
        self.assertEqual(store.read_file(slug, "request.md", self.root), "version two")

    def test_checklist_line_with_all_keys(self):
        items = store.parse_checklist_text(
            "- [ ] FF-3 Add intake form <!-- task: adhoc-x premium: true cloud: false deps: FF-1,FF-2 filed: 2026-11-13T10:00 -->")
        self.assertEqual(items, [{"id": "FF-3", "title": "Add intake form", "ticked": False,
                                  "meta": {"task": "adhoc-x", "premium": "true", "cloud": "false",
                                           "deps": "FF-1,FF-2", "filed": "2026-11-13T10:00"}}])

    def test_empty_value_does_not_swallow_the_next_key(self):
        item = store.parse_checklist_text("- [x] FF-1 T <!-- deps: premium: true -->")[0]
        self.assertTrue(item["ticked"])
        self.assertEqual(item["meta"], {"deps": "", "premium": "true"})

    def test_lines_that_are_not_items_are_ignored(self):
        self.assertEqual(store.parse_checklist_text("# Title\n\nsome prose\n- [ ] not an item id\n"), [])

    def test_status_derivation(self):
        cases = [
            ([], "Grilling"),
            (["- [ ] FF-1 a"], "Planned"),
            (["- [ ] FF-1 a <!-- task: t -->", "- [ ] FF-2 b"], "Filed"),
            (["- [ ] FF-1 a <!-- filed: 2026-11-13 -->"], "Filed"),
            (["- [x] FF-1 a", "- [ ] FF-2 b"], "Building"),
            (["- [x] FF-1 a", "- [x] FF-2 b"], "Done"),
        ]
        for lines, expected in cases:
            with self.subTest(expected=expected, lines=lines):
                self.assertEqual(store.derive_status(store.parse_checklist_text("\n".join(lines))), expected)

    def test_progress_counts_ticked_over_total(self):
        items = store.parse_checklist_text("- [x] FF-1 a\n- [ ] FF-2 b\n- [x] FF-3 c")
        self.assertEqual(store.progress(items), (2, 3))

    def test_fixture_with_seven_unfiled_items_is_planned(self):
        # A fixture, not the live features/feature-forge entry: that entry's status changes as its tasks are filed and merged.
        slug = store.create_feature("Fixture", "x", self.root)
        store.write_file(slug, "checklist.md", seven_unfiled, self.root)
        items = store.parse_checklist(slug, self.root)
        self.assertEqual(len(items), 7)
        self.assertFalse(any(i["ticked"] for i in items))
        self.assertEqual(store.derive_status(items), "Planned")

    def test_list_features_reports_title_status_progress_and_repo(self):
        slug = store.create_feature("Alpha", "repo: some-repo\nbuild it", self.root)
        store.write_file(slug, "checklist.md", "# Checklist: Alpha\n\n- [x] FF-1 a\n- [ ] FF-2 b\n", self.root)
        (row,) = store.list_features(self.root)
        self.assertEqual((row["slug"], row["title"], row["repo"]), (slug, "Alpha", "some-repo"))
        self.assertEqual((row["status"], row["ticked"], row["total"]), ("Building", 1, 2))

    def test_list_features_on_a_missing_folder(self):
        self.assertEqual(store.list_features(self.root / "nowhere"), [])



class SavedOrderTests(unittest.TestCase):
    """order.json: the owner's saved priority order of the feature list (feature 'feature-forge-list-needs-to-be-sort-able-by-priority', FF-1/1a)."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.slugs = [store.create_feature(t, "x", self.root) for t in ("Cherry", "Apple", "Banana")]

    def names(self):
        return [f["slug"] for f in store.list_features(self.root)]

    def done(self, slug):
        store.write_file(slug, "checklist.md", "# Checklist\n\n- [x] FF-1 Only item <!-- deps: -->\n", self.root)

    def test_without_a_saved_order_the_list_is_by_name_and_creating_a_feature_writes_no_order_file(self):
        self.assertEqual(self.names(), ["apple", "banana", "cherry"])
        self.assertFalse((self.root / store.ORDER_FILE).exists())
        self.assertEqual(store.read_order(self.root), [])

    def test_the_saved_order_comes_first_and_unlisted_features_follow_by_name(self):
        store.write_order(self.root, ["cherry", "apple"])
        self.assertEqual(self.names(), ["cherry", "apple", "banana"])
        store.create_feature("Aardvark", "x", self.root)
        store.write_order(self.root, ["cherry"])
        self.assertEqual(self.names(), ["cherry", "aardvark", "apple", "banana"])

    def test_a_new_feature_goes_to_the_bottom_of_a_saved_order(self):
        store.write_order(self.root, ["cherry", "banana", "apple"])
        store.create_feature("Aardvark", "x", self.root)
        self.assertEqual(store.read_order(self.root), ["cherry", "banana", "apple", "aardvark"])
        self.assertEqual(self.names(), ["cherry", "banana", "apple", "aardvark"])

    def test_slugs_that_are_not_features_repeats_and_non_text_entries_are_ignored(self):
        (self.root / store.ORDER_FILE).write_text(json.dumps(["gone", "banana", 7, "banana", "", None, "apple"]))
        self.assertEqual(store.read_order(self.root), ["gone", "banana", "apple"])
        self.assertEqual(self.names(), ["banana", "apple", "cherry"])
        store.write_order(self.root, ["apple", "apple", 3, "cherry"])
        self.assertEqual(json.loads((self.root / store.ORDER_FILE).read_text()), ["apple", "cherry"])

    def test_a_corrupt_order_file_or_one_that_is_not_a_list_falls_back_to_by_name(self):
        for text in ("{not json", json.dumps({"apple": 1}), json.dumps("apple"), ""):
            (self.root / store.ORDER_FILE).write_text(text)
            self.assertEqual(store.read_order(self.root), [], text)
            self.assertEqual(self.names(), ["apple", "banana", "cherry"], text)

    def test_ranks_are_one_based_in_list_order_and_a_done_feature_keeps_its_slot_but_gets_no_rank(self):
        store.write_order(self.root, ["cherry", "banana", "apple"])
        self.assertEqual(store.feature_ranks(self.root), {"cherry": 1, "banana": 2, "apple": 3})
        self.done("banana")
        self.assertEqual(self.names(), ["cherry", "banana", "apple"])                 # the slot is kept
        self.assertEqual(store.feature_ranks(self.root), {"cherry": 1, "apple": 2})   # and the ranks close up
        self.assertEqual(store.read_order(self.root), ["cherry", "banana", "apple"])
        self.assertEqual(store.feature_ranks(self.root / "nowhere"), {})

    def test_the_order_is_written_through_a_temp_file_and_one_rename_and_a_failed_write_leaves_the_old_file(self):
        store.write_order(self.root, ["cherry"])
        seen = []
        real = os.replace

        def spy(src, dst):
            seen.append((Path(src).name.startswith(".order-"), Path(dst).name, json.loads(Path(src).read_text())))
            return real(src, dst)
        with mock.patch("os.replace", spy):
            store.write_order(self.root, ["apple", "cherry"])
        self.assertEqual(seen, [(True, "order.json", ["apple", "cherry"])])

        def boom(src, dst):
            raise OSError("disk full")
        with mock.patch("os.replace", boom):
            with self.assertRaises(OSError):
                store.write_order(self.root, ["banana"])
        self.assertEqual(store.read_order(self.root), ["apple", "cherry"])
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".order-")], [])   # no temp file left behind


class PlacedRanksTests(unittest.TestCase):
    def test_only_features_named_in_the_saved_order_have_a_rank_and_done_ones_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "features"
            for title in ("Cherry", "Apple", "Banana"):
                store.create_feature(title, "x", root)
            self.assertEqual(store.placed_ranks(root), {})                                  # nothing placed: nothing ranked
            store.write_order(root, ["cherry", "ghost", "apple"])
            self.assertEqual(store.placed_ranks(root), {"cherry": 1, "apple": 2})          # banana is unplaced; a slug that is no feature is skipped
            self.assertEqual(store.feature_ranks(root), {"cherry": 1, "apple": 2, "banana": 3})   # the list position still covers everything
            store.write_file("cherry", "checklist.md", "# Checklist\n\n- [x] FF-1 Only item <!-- deps: -->\n", root)
            self.assertEqual(store.list_features(root)[0]["status"], "Done")
            self.assertEqual(store.placed_ranks(root), {"apple": 1})                        # a Done feature has no rank and the ranks close up
            self.assertEqual(store.placed_ranks(root / "nowhere"), {})


if __name__ == "__main__":
    unittest.main()
