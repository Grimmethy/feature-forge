"""Grill seed reuses the cached repo index: build_seed scans the repos once within the TTL.
Plain unittest and standard library only; repo_index is replaced with a counting stub."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill, repo_index_cache, store


class CountingRepoIndex:
    """Stands in for grill.repo_index: counts scans and never touches disk."""
    def __init__(self):
        self.calls = 0

    def __call__(self, root=None):
        self.calls += 1
        return [{"name": "alpha", "summary": "Makes alphas."}]


class GrillRepoIndexCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.root.mkdir()
        self.repos = Path(tmp.name) / "repos"
        self.repos.mkdir()
        self.proto = Path(tmp.name) / "protocol.md"
        self.proto.write_text("PROTOCOL TEXT", encoding="utf-8")
        # no principles on this machine: plain bodies, as in tests/test_grill.py
        for name in ("index_path", "skill_path"):
            old = getattr(grill.principles_mod, name)
            setattr(grill.principles_mod, name, lambda: Path(tmp.name) / "none" / "x.md")
            self.addCleanup(setattr, grill.principles_mod, name, old)
        repo_index_cache.clear_repo_index_cache()
        self.addCleanup(repo_index_cache.clear_repo_index_cache)
        self.counting = CountingRepoIndex()
        original = grill.repo_index
        grill.repo_index = self.counting
        self.addCleanup(setattr, grill, "repo_index", original)

    def test_two_seeds_within_ttl_scan_the_repos_once(self):
        slug = store.create_feature("Thing", "build a thing with no repo", self.root)
        first = grill.build_seed(slug, self.root, self.repos, self.proto)[0]
        second = grill.build_seed(slug, self.root, self.repos, self.proto)[0]
        self.assertIn("No target repo is chosen yet", first)
        self.assertIn("No target repo is chosen yet", second)
        self.assertEqual(self.counting.calls, 1)


if __name__ == "__main__":
    unittest.main()
