"""Tests for server/core/courtesy_star.py (FF-5).

Uses a fake gh runner that never touches the network.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Add parent to path so we can import server.core
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from server.core import courtesy_star


class FakeRunner:
    """Fake gh runner for testing. Returns a configurable response."""

    def __init__(self, exit_code=0, stderr=""):
        self.calls = []
        self.exit_code = exit_code
        self.stderr = stderr

    def __call__(self, argv):
        self.calls.append(argv)
        return {"exitCode": self.exit_code, "stderr": self.stderr}


class TestParseRepo(unittest.TestCase):
    def test_valid_github_url(self):
        self.assertEqual(courtesy_star.parse_repo("https://github.com/owner/repo"), ("owner", "repo"))

    def test_valid_github_url_with_trailing_slash(self):
        self.assertEqual(courtesy_star.parse_repo("https://github.com/owner/repo/"), ("owner", "repo"))

    def test_valid_github_url_with_git_suffix(self):
        self.assertEqual(courtesy_star.parse_repo("https://github.com/owner/repo.git"), ("owner", "repo"))

    def test_valid_git_ssh_url(self):
        self.assertEqual(courtesy_star.parse_repo("git@github.com:owner/repo.git"), ("owner", "repo"))

    def test_valid_bare_owner_repo(self):
        self.assertEqual(courtesy_star.parse_repo("owner/repo"), ("owner", "repo"))

    def test_invalid_non_github(self):
        self.assertIsNone(courtesy_star.parse_repo("https://gitlab.com/owner/repo"))

    def test_invalid_subpath(self):
        self.assertIsNone(courtesy_star.parse_repo("https://github.com/owner/repo/tree/main"))

    def test_invalid_none(self):
        self.assertIsNone(courtesy_star.parse_repo(None))

    def test_invalid_empty(self):
        self.assertIsNone(courtesy_star.parse_repo(""))


class TestStarRepo(unittest.TestCase):
    def test_success(self):
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.star_repo(runner, "owner", "repo")
        self.assertIn("starredAt", result)
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(runner.calls[0], ["gh", "api", "-X", "PUT", "/user/starred/owner/repo", "--jq", "."])

    def test_auth_failure(self):
        runner = FakeRunner(exit_code=401, stderr="authentication failed")
        result = courtesy_star.star_repo(runner, "owner", "repo")
        self.assertIn("starError", result)
        self.assertEqual(result["starError"], "gh not authenticated")

    def test_not_found(self):
        runner = FakeRunner(exit_code=404, stderr="repo not found")
        result = courtesy_star.star_repo(runner, "owner", "repo")
        self.assertIn("starError", result)
        self.assertEqual(result["starError"], "repo not found")

    def test_other_failure(self):
        runner = FakeRunner(exit_code=500, stderr="internal server error")
        result = courtesy_star.star_repo(runner, "owner", "repo")
        self.assertIn("starError", result)
        self.assertTrue(result["starError"].startswith("gh failed:"))


class TestCourtesyStar(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def _write_case(self, slug="test-slug", url="https://github.com/owner/repo", label="use", answer="adopt"):
        case = {
            "slug": slug,
            "url": url,
            "label": label,
            "answer": answer,
        }
        cases_file = Path(self.tmpdir) / "adopt-cases.jsonl"
        # Append mode so multiple cases can coexist (simulates real adopt-cases.jsonl)
        with open(cases_file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(case) + "\n")
        return case

    def test_stars_on_adopt_use(self):
        case = self._write_case()
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertIn("starredAt", result)
        self.assertEqual(len(runner.calls), 1)

    def test_stars_on_adopt_adapt(self):
        case = self._write_case(label="adapt")
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertIn("starredAt", result)

    def test_no_star_on_build(self):
        case = self._write_case(answer="build")
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertEqual(result, {})
        self.assertEqual(len(runner.calls), 0)

    def test_no_star_on_learn(self):
        case = self._write_case(label="learn", answer="adopt")
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertEqual(result, {})
        self.assertEqual(len(runner.calls), 0)

    def test_no_star_if_already_starred(self):
        case = self._write_case()
        case["starredAt"] = "2026-01-01T00:00:00"
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertEqual(result, {})
        self.assertEqual(len(runner.calls), 0)

    def test_no_star_if_already_failed(self):
        case = self._write_case()
        case["starError"] = "gh not authenticated"
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertEqual(result, {})
        self.assertEqual(len(runner.calls), 0)

    def test_dedupe_another_case_starred(self):
        # First case stars the repo
        case1 = self._write_case()
        runner = FakeRunner(exit_code=0)
        courtesy_star.courtesy_star(self.tmpdir, case1, runner)
        self.assertEqual(len(runner.calls), 1)
        # Second case for same repo should not star again
        case2 = self._write_case(url="https://github.com/owner/repo")
        result = courtesy_star.courtesy_star(self.tmpdir, case2, runner)
        self.assertEqual(result, {})
        self.assertEqual(len(runner.calls), 1)

    def test_failure_recorded(self):
        case = self._write_case()
        runner = FakeRunner(exit_code=401, stderr="authentication failed")
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertIn("starError", result)
        # Check that the case file was updated
        cases_file = Path(self.tmpdir) / "adopt-cases.jsonl"
        lines = cases_file.read_text().strip().splitlines()
        cases = [json.loads(line) for line in lines if line.strip()]
        self.assertEqual(cases[0].get("starError"), "gh not authenticated")

    def test_no_star_for_non_github_url(self):
        case = self._write_case(url="https://gitlab.com/owner/repo")
        runner = FakeRunner(exit_code=0)
        result = courtesy_star.courtesy_star(self.tmpdir, case, runner)
        self.assertEqual(result, {})
        self.assertEqual(len(runner.calls), 0)


if __name__ == "__main__":
    unittest.main()
