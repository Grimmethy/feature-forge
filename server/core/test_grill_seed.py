"""Tests for grill_seed module: docs_section and tree_lines helpers."""
import os
import tempfile
import unittest
from pathlib import Path

from . import grill_seed


class TestGrillSeed(unittest.TestCase):
    """Test the grill_seed helpers for grill session seeding."""

    def setUp(self):
        """Create a temporary directory with test files."""
        self.tmpdir = tempfile.mkdtemp()
        self.repo = Path(self.tmpdir)

    def tearDown(self):
        """Clean up temporary directory."""
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_docs_section_four_docs(self):
        """Test (a): a four-doc repo's seed contains each doc name and size and none of the sentinel body strings."""
        # Create all four docs
        for doc in grill_seed.DOCS:
            self.repo.joinpath(doc).write_text(f"# {doc}\n\nSome content here.\n")

        lines, stats = grill_seed.docs_section(self.repo)

        # Check that all docs are listed
        for doc in grill_seed.DOCS:
            found = any(doc in line for line in lines)
            self.assertTrue(found, f"Doc {doc} not found in lines: {lines}")

        # Check that doc names appear with sizes
        for doc in grill_seed.DOCS:
            doc_path = self.repo / doc
            expected_size = len(doc_path.read_text())
            found = any(f"{doc} ({expected_size} chars)" in line for line in lines)
            self.assertTrue(found, f"Doc {doc} with size {expected_size} not found in lines: {lines}")

        # Check that no body text is included (sentinel strings)
        body_strings = ["Some content here", "body text", "detailed"]
        for bs in body_strings:
            self.assertNotIn(bs, "\n".join(lines), f"Body string '{bs}' should not be in output")

        # Check stats
        self.assertEqual(stats["docs_listed"], 4)
        self.assertEqual(stats["docs_checked_missing"], 0)

    def test_docs_section_no_heading(self):
        """Test (b): a doc with no heading is still listed with '(no heading)'."""
        # Create a doc without a heading
        doc_path = self.repo / "CONTEXT.md"
        doc_path.write_text("Just some text without a heading.\n")

        lines, stats = grill_seed.docs_section(self.repo)

        # Check that the doc is listed with (no heading)
        found = any("(no heading)" in line for line in lines)
        self.assertTrue(found, "No heading marker not found in lines: {lines}")

        # Check that the doc name appears
        found = any("CONTEXT.md" in line for line in lines)
        self.assertTrue(found, "CONTEXT.md not found in lines: {lines}")

    def test_tree_lines_includes_excludes(self):
        """Test (c): the tree includes expected files and excludes others."""
        # Create a structure:
        # server/queue/handler.py
        # server/core/main.py
        # python/dashboard/templates/x.html
        # queue/x.py (should be excluded)
        # root_file.txt

        # Create directories
        (self.repo / "server" / "queue").mkdir(parents=True, exist_ok=True)
        (self.repo / "server" / "core").mkdir(parents=True, exist_ok=True)
        (self.repo / "python" / "dashboard" / "templates").mkdir(parents=True, exist_ok=True)
        (self.repo / "queue").mkdir(parents=True, exist_ok=True)

        # Create files
        (self.repo / "server" / "queue" / "handler.py").write_text("handler")
        (self.repo / "server" / "core" / "main.py").write_text("main")
        (self.repo / "python" / "dashboard" / "templates" / "x.html").write_text("html")
        (self.repo / "queue" / "x.py").write_text("queue x")
        (self.repo / "root_file.txt").write_text("root")

        lines, stats = grill_seed.tree_lines(self.repo)

        # Check that expected files are included
        all_text = "\n".join(lines)
        self.assertIn("server/queue/handler.py", all_text, "server/queue/handler.py should be in tree")
        self.assertIn("python/dashboard/templates/x.html", all_text, "python/dashboard/templates/x.html should be in tree")

        # Check that root queue/x.py is excluded (queue is in SKIP_ROOT_CHILDREN)
        self.assertNotIn("queue/x.py", all_text, "queue/x.py should not be in tree (root queue dir skipped)")

        # Check that a depth-3 file is included (server/queue/handler.py is depth 3)
        self.assertTrue(any("server/queue/handler.py" in line for line in lines),
                        "Depth-3 file should be included")

    def test_tree_lines_stats_with_skipped_dir(self):
        """Test (d): the recorded stats are correct when a skipped directory is present."""
        # Create a structure with a skipped directory (queue)
        (self.repo / "queue").mkdir(parents=True, exist_ok=True)
        (self.repo / "queue" / "job1.py").write_text("job1")
        (self.repo / "queue" / "job2.py").write_text("job2")
        (self.repo / "server").mkdir(parents=True, exist_ok=True)
        (self.repo / "server" / "main.py").write_text("main")

        lines, stats = grill_seed.tree_lines(self.repo)

        # Check that stats include skipped count
        self.assertIn("tree_skipped_by_rule", stats, "Stats should include tree_skipped_by_rule")
        self.assertGreater(stats["tree_skipped_by_rule"], 0,
                           "Should have skipped some entries (queue dir)")

        # Check that tree_skipped_by_rule is an integer
        self.assertIsInstance(stats["tree_skipped_by_rule"], int,
                              "tree_skipped_by_rule should be an integer")

    def test_seed_under_20000_chars(self):
        """Test (e): a seed for a large temp repo is under 20,000 characters."""
        # Create a repo with many files to test the cap
        (self.repo / "server").mkdir(parents=True, exist_ok=True)
        (self.repo / "client").mkdir(parents=True, exist_ok=True)

        # Create many files (more than TREE_MAX_LINES=300 to trigger truncation)
        for i in range(200):
            (self.repo / "server" / f"file{i}.py").write_text(f"content {i}\n")
            (self.repo / "client" / f"file{i}.js").write_text(f"content {i}\n")

        lines, stats = grill_seed.tree_lines(self.repo)

        # Calculate total characters
        total_chars = sum(len(line) + 1 for line in lines)  # +1 for newline

        # Check that total is under 20,000 characters
        self.assertLess(total_chars, 20_000,
                        f"Total characters {total_chars} should be under 20,000")

        # Check that truncation happened (we have many files)
        self.assertTrue(stats.get("tree_truncated", False),
                        "Tree should be truncated when there are many files")


if __name__ == "__main__":
    unittest.main()
