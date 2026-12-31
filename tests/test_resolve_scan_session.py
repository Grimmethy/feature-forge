"""A scan session reads each queue folder and each record title once however many ids are looked up (friction 2688: the check-off sweep took 3.5 minutes)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import resolve_task


class ScanSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pipe = Path(tmp.name) / "pipe"
        for state in resolve_task.QUEUE_STATES:
            (self.pipe / "queue" / state).mkdir(parents=True)
        for n in range(5):
            (self.pipe / "queue" / "pending" / f"adhoc-task-{n}.json").write_text(json.dumps({"title": f"Title number {n}"}))
        self.lists = 0
        self.reads = 0
        self._stems, self._title = resolve_task._stems, resolve_task._title
        real_glob = Path.glob

        def counting_glob(path, pattern):
            if pattern == "*.json":
                self.lists += 1
            return real_glob(path, pattern)
        Path.glob = counting_glob
        self.addCleanup(setattr, Path, "glob", real_glob)

    def _lookups(self):
        for i in range(20):
            resolve_task.resolveTaskId(self.pipe, f"missing-id-{i}")

    def test_without_a_session_every_miss_lists_every_folder_again(self):
        self._lookups()
        self.assertGreaterEqual(self.lists, 20 * len(resolve_task.QUEUE_STATES))

    def test_inside_a_session_each_folder_is_listed_once(self):
        with resolve_task.scan_session():
            self._lookups()
        self.assertEqual(self.lists, len(resolve_task.QUEUE_STATES))

    def test_the_session_does_not_leak_and_results_are_unchanged(self):
        with resolve_task.scan_session():
            self.assertEqual(resolve_task.resolveTaskId(self.pipe, "adhoc-task-3")["resolved"], "adhoc-task-3")
            self.assertEqual(resolve_task.resolveTaskId(self.pipe, "number 2")["resolved"], "adhoc-task-2")
        self.assertIsNone(resolve_task._SCAN)
        (self.pipe / "queue" / "pending" / "adhoc-new-9.json").write_text("{}")
        self.assertEqual(resolve_task.resolveTaskId(self.pipe, "adhoc-new-9")["resolved"], "adhoc-new-9")

    def test_the_checkoff_sweep_runs_every_feature_inside_one_session(self):
        from server.core import checkoff, filing, status, store
        seen = []
        real_sync, real_projects = status.sync, filing.all_projects
        status.sync = lambda *a, **k: (seen.append(resolve_task._SCAN is not None), {"ticked": [], "states": {}})[1]
        filing.all_projects = lambda: []
        self.addCleanup(setattr, status, "sync", real_sync)
        self.addCleanup(setattr, filing, "all_projects", real_projects)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "features"
            store.create_feature("One", "x\nrepo: a", root)
            store.create_feature("Two", "y\nrepo: a", root)
            checkoff.sweep(root, dry_run=True)
        self.assertEqual(seen, [True, True])
        self.assertIsNone(resolve_task._SCAN)


if __name__ == "__main__":
    unittest.main()
