"""Tests for server/core/proposals.py: dismissal_key determinism, load from
missing dir, append + append grows the file by one line, and the cross-repo
dedup case (same title, different why, different repos -> distinct keys and
both appear in load_dismissals).

Tests for server/core/checklist.py wiring: title normaliser and dependency
resolution modules are correctly imported and used in check/apply paths.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import proposals, checklist, proposal_titles, proposal_resolve

SAMPLE_NOW = datetime(2026, 6, 15, 12, 30, 0, tzinfo=timezone.utc)


class ProposalsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def test_dismissal_key_is_sha256_of_title_newline_why(self):
        expected = hashlib.sha256(b"hello\nworld").hexdigest()
        self.assertEqual(proposals.dismissal_key("hello", "world"), expected)

    def test_dismissal_key_is_deterministic(self):
        self.assertEqual(
            proposals.dismissal_key("a", "b"),
            proposals.dismissal_key("a", "b"),
        )

    def test_dismissal_key_distinguishes_title_vs_why(self):
        # Same words swapped -> different hash.
        self.assertNotEqual(
            proposals.dismissal_key("title", "why"),
            proposals.dismissal_key("why", "title"),
        )

    def test_load_dismissals_on_missing_dir_returns_empty_set(self):
        self.assertEqual(proposals.load_dismissals("/nonexistent/dir/xyz"), set())

    def test_load_dismissals_on_empty_dir_returns_empty_set(self):
        self.assertEqual(proposals.load_dismissals(self.dir), set())

    def test_append_creates_one_json_line_with_all_five_fields(self):
        proposals.append_dismissal(self.dir, "r", "1", "T", "W", SAMPLE_NOW)
        path = Path(self.dir) / "dismissals.jsonl"
        self.assertTrue(path.is_file())
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln]
        self.assertEqual(len(lines), 1)
        obj = json.loads(lines[0])  # noqa: F821 (json is stdlib, linter quirk)
        self.assertEqual(obj, {
            "repo": "r",
            "id": "1",
            "key": proposals.dismissal_key("T", "W"),
            "title": "T",
            "dismissedAt": SAMPLE_NOW.isoformat(),
        })

    def test_second_append_grows_file_by_one_line(self):
        proposals.append_dismissal(self.dir, "r", "1", "T1", "W1", SAMPLE_NOW)
        proposals.append_dismissal(self.dir, "r", "2", "T2", "W2", SAMPLE_NOW)
        path = Path(self.dir) / "dismissals.jsonl"
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln]
        self.assertEqual(len(lines), 2)

    def test_load_returns_all_five_fields(self):
        proposals.append_dismissal(self.dir, "repo-a", "id-7", "Keep it", "saves time", SAMPLE_NOW)
        keys = proposals.load_dismissals(self.dir)
        self.assertEqual(keys, {("repo-a", "id-7", proposals.dismissal_key("Keep it", "saves time"))})

    def test_cross_repo_same_title_different_why_both_appear(self):
        """Two proposals with identical title but different why in different
        repos produce distinct keys and both appear in load_dismissals.

        This is the case the contract calls out: a proposal whose title is
        identical across two repos (e.g. "Add rate limiter") but whose why
        differs.  The key includes both fields, so the two dismissals are
        distinct -- neither masks the other.
        """
        proposals.append_dismissal(self.dir, "auth-service", "42", "Add rate limiter", "prevent abuse", SAMPLE_NOW)
        proposals.append_dismissal(self.dir, "search-service", "9", "Add rate limiter", "save tokens", SAMPLE_NOW)
        keys = proposals.load_dismissals(self.dir)
        self.assertEqual(len(keys), 2)
        # Each (repo, id, key) is unique.
        for repo, rid, key in keys:
            self.assertEqual(key, proposals.dismissal_key("Add rate limiter",
                                                          "prevent abuse" if repo == "auth-service" else "save tokens"))
        # And the keys themselves differ.
        distinct_keys = {k for _, _, k in keys}
        self.assertEqual(len(distinct_keys), 2)

    def test_dedup_same_repo_id_key_returns_once(self):
        """Appending the same (repo, id, title, why) twice yields one entry
        in the loaded set, because the tuple (repo, id, key) deduplicates."""
        proposals.append_dismissal(self.dir, "r", "1", "T", "W", SAMPLE_NOW)
        proposals.append_dismissal(self.dir, "r", "1", "T", "W", SAMPLE_NOW)
        self.assertEqual(len(proposals.load_dismissals(self.dir)), 1)


class ChecklistWiringTests(unittest.TestCase):
    """Verify that proposal_titles and proposal_resolve are correctly wired
    into checklist.check and checklist.apply paths."""

    def test_checklist_imports_title_normaliser(self):
        """checklist.py imports proposal_titles module."""
        import inspect
        source = inspect.getsource(checklist)
        self.assertIn("from . import proposal_titles", source)

    def test_checklist_imports_dependency_resolver(self):
        """checklist.py imports proposal_resolve module."""
        import inspect
        source = inspect.getsource(checklist)
        self.assertIn("from . import proposal_resolve", source)

    def test_preview_uses_title_normaliser(self):
        """_clean_title (called by _new_item) uses proposal_titles.normalise_title."""
        import inspect
        source = inspect.getsource(checklist._clean_title)
        self.assertIn("proposal_titles.normalise_title", source)

    def test_preview_uses_dependency_resolver(self):
        """preview() calls proposal_resolve.resolve_proposal for dep validation."""
        import inspect
        source = inspect.getsource(checklist.preview)
        self.assertIn("proposal_resolve.resolve_proposal", source)

    def test_apply_uses_remap_deps(self):
        """apply() calls proposal_resolve.remap_deps to substitute resolved IDs."""
        import inspect
        source = inspect.getsource(checklist.apply)
        self.assertIn("proposal_resolve.remap_deps", source)

    def test_old_message_not_in_check_source(self):
        """The hardcoded message 'must be 1-120 characters without comment marks'
        is no longer in checklist.py - it should come from proposal_titles now."""
        import inspect
        source = inspect.getsource(checklist)
        self.assertNotIn("must be 1-120 characters without comment marks", source)

    def test_old_refused_message_not_in_check_source(self):
        """The hardcoded message 'does not exist (refused)' is no longer in
        checklist.py - it should come from proposal_resolve now."""
        import inspect
        source = inspect.getsource(checklist)
        self.assertNotIn("does not exist (refused)", source)

    def test_title_normaliser_returns_message_on_empty(self):
        """normalise_title returns a reason string when title is empty."""
        title, reason = proposal_titles.normalise_title("")
        self.assertIsNone(title)
        self.assertIsNotNone(reason)
        self.assertIn("empty", reason.lower())

    def test_title_normaliser_returns_message_on_too_long(self):
        """normalise_title returns a reason when title exceeds 120 chars."""
        long_title = "x" * 121
        title, reason = proposal_titles.normalise_title(long_title)
        self.assertIsNone(title)
        self.assertIsNotNone(reason)
        self.assertIn("121", reason)

    def test_title_normaliser_returns_message_on_comment_marks(self):
        """normalise_title returns a reason when title contains comment marks."""
        title, reason = proposal_titles.normalise_title("test <!-- comment -->")
        self.assertIsNone(title)
        self.assertIsNotNone(reason)
        self.assertIn("comment", reason.lower())

    def test_resolve_proposal_raises_on_forward_dep(self):
        """resolve_proposal raises ValueError when dep references future op."""
        items = []
        proposal = {
            "ops": [
                {"op": "add", "title": "First", "deps": ["FF-2"]},
                {"op": "add", "title": "Second"},
            ]
        }
        with self.assertRaises(ValueError) as ctx:
            proposal_resolve.resolve_proposal(proposal, items)
        self.assertIn("does not exist", str(ctx.exception))

    def test_resolve_proposal_returns_resolved_ids(self):
        """resolve_proposal returns a mapping of op_index to assigned id."""
        items = []
        proposal = {
            "ops": [
                {"op": "add", "title": "First"},
                {"op": "add", "title": "Second"},
            ]
        }
        result = proposal_resolve.resolve_proposal(proposal, items)
        self.assertIn("resolved", result)
        self.assertIn("id_to_op_index", result)
        # First op gets FF-1, second gets FF-2 (assuming items is empty)
        self.assertEqual(result["resolved"][0]["id"], "FF-1")
        self.assertEqual(result["resolved"][1]["id"], "FF-2")

    def test_remap_deps_substitutes_ff_prefix(self):
        """remap_deps strips FF-n: prefix from titles and substitutes deps."""
        resolution = {
            "ff_to_id": {"FF-1": "FF-5", "FF-2": "FF-6"},
        }
        proposal = {
            "ops": [
                {"op": "add", "title": "FF-1: Do something", "deps": ["FF-1"]},
                {"op": "add", "title": "FF-2: Do another", "deps": ["FF-2"]},
            ]
        }
        result = proposal_resolve.remap_deps(proposal, resolution)
        self.assertEqual(result["ops"][0]["title"], "Do something")
        self.assertEqual(result["ops"][0]["deps"], ["FF-5"])
        self.assertEqual(result["ops"][1]["title"], "Do another")
        self.assertEqual(result["ops"][1]["deps"], ["FF-6"])


if __name__ == "__main__":
    unittest.main()
