"""Tests for the merge-triggered check-off sweep wired into GET /api/features (server/merge_trigger.py, server/app.py).
Plain unittest, through Flask's test client, on temp projects and a recording fake of checkoff.sweep.
Skipped (not failed) where flask or markdown is not installed. Run: python3 -m unittest tests.test_merge_trigger"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import checkoff, filing
except ImportError:
    create_app = checkoff = filing = None

LEDGER_RELPATH = Path("queue") / "main-push-ledger.jsonl"


def merge_row():
    return json.dumps({"type": "merge", "task": "t"}) + "\n"


def other_row():
    return json.dumps({"type": "other", "task": "t"}) + "\n"


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class MergeTriggeredSweepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.features_root = base / "features"
        self.features_root.mkdir()
        self.project = base / "project"
        (self.project / "queue").mkdir(parents=True)
        self.ledger = self.project / LEDGER_RELPATH
        self.sweeps = []  # the dry_run flag of every sweep the app ran

        def fake_sweep(root=None, dry_run=True):
            self.sweeps.append(dry_run)
            return {"dryRun": dry_run, "ticked": [], "undecided": [], "rule_summary": {}, "features": 0}

        for patcher in (
            mock.patch.object(checkoff, "sweep", side_effect=fake_sweep),
            mock.patch.object(filing, "all_projects", return_value=[{"label": "project", "repoRoot": str(self.project)}]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = create_app(self.features_root).test_client()
        # Spy on POST so the tests can prove no POST /api/features/sweep was made.
        post_patch = mock.patch.object(self.client, "post", wraps=self.client.post)
        self.post_spy = post_patch.start()
        self.addCleanup(post_patch.stop)

    def write_ledger(self, text):
        self.ledger.write_text(text, encoding="utf-8")

    def append(self, text):
        with open(self.ledger, "a", encoding="utf-8") as f:
            f.write(text)

    def get_features(self):
        r = self.client.get("/api/features")
        self.assertEqual(r.status_code, 200)
        return r

    def posted_sweep(self):
        return any(c.args and c.args[0] == "/api/features/sweep" for c in self.post_spy.call_args_list)

    def test_new_merge_row_triggers_one_sweep_without_a_post(self):
        self.write_ledger(other_row())
        self.get_features()  # first sight is the baseline
        self.append(merge_row())
        self.get_features()
        self.assertEqual(self.sweeps, [False])  # one real (non-dry) sweep
        self.assertFalse(self.posted_sweep())

    def test_burst_of_two_merge_rows_gives_one_sweep(self):
        self.write_ledger(other_row())
        self.get_features()
        self.append(merge_row() + merge_row())
        self.get_features()
        self.assertEqual(len(self.sweeps), 1)

    def test_unchanged_ledger_gives_no_sweep(self):
        self.write_ledger(other_row())
        self.get_features()
        self.get_features()
        self.get_features()
        self.assertEqual(self.sweeps, [])

    def test_non_merge_rows_give_no_sweep(self):
        self.write_ledger(other_row())
        self.get_features()
        self.append(other_row() + other_row())
        self.get_features()
        self.assertEqual(self.sweeps, [])

    def test_missing_ledger_gives_200_and_no_sweep(self):
        self.assertFalse(self.ledger.exists())
        self.get_features()
        self.get_features()
        self.assertEqual(self.sweeps, [])

    def test_unreadable_ledger_gives_200_and_is_retried_on_next_get(self):
        self.write_ledger(other_row())
        self.get_features()  # baseline
        # Make the ledger unreadable: a directory where the file was. The GET still answers 200 and nothing is swept.
        self.ledger.unlink()
        self.ledger.mkdir()
        self.get_features()
        self.assertEqual(self.sweeps, [])
        # Readable again, with a merge row added: the next GET reads from the last good offset and sweeps.
        self.ledger.rmdir()
        self.write_ledger(other_row() + merge_row())
        self.get_features()
        self.assertEqual(self.sweeps, [False])


if __name__ == "__main__":
    unittest.main()
