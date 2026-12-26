"""Tests for grill.master_repo_candidates: directories under the repos root that have a repos.yaml regular file at their top.
Plain unittest and standard library only; every root is a temporary directory."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill


class MasterRepoCandidatesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._saved_env = os.environ.get("FEATUREFORGE_REPOS_ROOT")

    def tearDown(self):
        if self._saved_env is None:
            os.environ.pop("FEATUREFORGE_REPOS_ROOT", None)
        else:
            os.environ["FEATUREFORGE_REPOS_ROOT"] = self._saved_env
        self._tmp.cleanup()

    def _repo(self, name, with_yaml=True):
        d = self.root / name
        d.mkdir()
        if with_yaml:
            (d / "repos.yaml").write_text("repos: []\n", encoding="utf-8")
        return d

    def test_lists_only_dirs_with_repos_yaml_file(self):
        self._repo("alpha")
        self._repo("beta", with_yaml=False)
        got = grill.master_repo_candidates(self.root)
        self.assertEqual([r["name"] for r in got], ["alpha"])

    def test_path_is_full_path_string(self):
        self._repo("alpha")
        got = grill.master_repo_candidates(self.root)
        self.assertEqual(got, [{"name": "alpha", "path": str(self.root / "alpha")}])

    def test_dot_folders_are_skipped(self):
        self._repo(".hidden")
        self._repo("visible")
        got = grill.master_repo_candidates(self.root)
        self.assertEqual([r["name"] for r in got], ["visible"])

    def test_skip_repo_names_are_skipped(self):
        self._repo("proj-pipeline")
        self._repo("proj-manual")
        self._repo("plain")
        got = grill.master_repo_candidates(self.root)
        self.assertEqual([r["name"] for r in got], ["plain"])

    def test_repos_yaml_directory_is_rejected(self):
        d = self._repo("tricky", with_yaml=False)
        (d / "repos.yaml").mkdir()
        self._repo("good")
        got = grill.master_repo_candidates(self.root)
        self.assertEqual([r["name"] for r in got], ["good"])

    def test_plain_files_at_root_are_ignored(self):
        (self.root / "stray.txt").write_text("x", encoding="utf-8")
        self._repo("alpha")
        got = grill.master_repo_candidates(self.root)
        self.assertEqual([r["name"] for r in got], ["alpha"])

    def test_sorted_by_name(self):
        self._repo("zeta")
        self._repo("alpha")
        self._repo("mid")
        got = grill.master_repo_candidates(self.root)
        self.assertEqual([r["name"] for r in got], ["alpha", "mid", "zeta"])

    def test_missing_root_returns_empty_list(self):
        missing = self.root / "does-not-exist"
        self.assertEqual(grill.master_repo_candidates(missing), [])

    def test_no_argument_uses_repos_root_env(self):
        self._repo("alpha")
        self._repo("nope", with_yaml=False)
        os.environ["FEATUREFORGE_REPOS_ROOT"] = str(self.root)
        got = grill.master_repo_candidates()
        self.assertEqual([r["name"] for r in got], ["alpha"])


if __name__ == "__main__":
    unittest.main()
