"""Lanes once created a stray feature-forge/ folder INSIDE this repo (11 files, never loaded by anything); a later piece then searched only that
folder and parked. The real UI is web/index.html plus web/*.js, served by server/app.py; tests are web/tests/ and tests/. The old files were moved
to Docs/archive/nested-feature-forge/ (nothing deleted). This test fails if a tracked path starts with 'feature-forge/' again."""
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def tracked_paths(root: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


class NoNestedFeatureForgeFolderTests(unittest.TestCase):
    def test_no_tracked_path_starts_with_feature_forge(self):
        stray = [p for p in tracked_paths(REPO_ROOT) if p.startswith("feature-forge/")]
        self.assertEqual(stray, [], "a nested feature-forge/ folder was recreated; the UI lives in web/, the server in server/, tests in web/tests/ and tests/")

    def test_the_archived_files_are_kept(self):
        kept = [p for p in tracked_paths(REPO_ROOT) if p.startswith("Docs/archive/nested-feature-forge/")]
        self.assertEqual(len(kept), 11)


if __name__ == "__main__":
    unittest.main()
