"""Tests for core.repo_line.read_repo_line (unittest, stdlib only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import repo_line  # noqa: E402


class ReadRepoLineTest(unittest.TestCase):
    def test_repo_line_returns_known_name(self):
        self.assertEqual(repo_line.read_repo_line("repo: x", ["x"]), "x")

    def test_trailing_text_after_name_is_ignored(self):
        self.assertEqual(repo_line.read_repo_line("repo: x. More text", ["x"]), "x")

    def test_comma_separated_takes_first_name(self):
        self.assertEqual(repo_line.read_repo_line("repo: x, y", ["x", "y"]), "x")

    def test_unknown_name_returns_empty(self):
        self.assertEqual(repo_line.read_repo_line("repo: unknown words", ["x"]), "")

    def test_no_repo_line_returns_empty(self):
        self.assertEqual(repo_line.read_repo_line("hello\nworld", ["x"]), "")

    def test_generator_known_repos_is_accepted(self):
        self.assertEqual(
            repo_line.read_repo_line("repo: y", (r for r in ["x", "y"])), "y")


if __name__ == "__main__":
    unittest.main()
