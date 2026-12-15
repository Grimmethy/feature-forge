"""Tests for server/merge_trigger.py (MergeSweepTrigger). Run: python -m unittest server.tests.test_merge_trigger"""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.merge_trigger import LEDGER_RELPATH, MergeSweepTrigger  # noqa: E402


def _row(kind):
    return json.dumps({"type": kind, "task": "x"}) + "\n"


class Counter:
    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    def __call__(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")


class MergeSweepTriggerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ledger = self.root / LEDGER_RELPATH
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.trigger = MergeSweepTrigger()
        self.sweep = Counter()

    def tearDown(self):
        self._tmp.cleanup()

    def append(self, text, path=None):
        with open(path or self.ledger, "a", encoding="utf-8") as f:
            f.write(text)

    def check(self, projects=None):
        self.trigger.check_and_sweep(projects if projects is not None else [self.root], self.sweep)

    def test_missing_ledger_no_exception_no_sweep(self):
        self.ledger.unlink(missing_ok=True)
        self.check()
        self.check()
        self.assertEqual(self.sweep.calls, 0)

    def test_existing_merges_on_first_sight_are_baseline(self):
        self.append(_row("merge") + _row("merge"))
        self.check()
        self.assertEqual(self.sweep.calls, 0)

    def test_one_appended_merge_sweeps_once_then_noop(self):
        self.append(_row("other"))
        self.check()
        self.append(_row("merge"))
        self.check()
        self.assertEqual(self.sweep.calls, 1)
        self.check()
        self.assertEqual(self.sweep.calls, 1)

    def test_non_merge_row_does_not_sweep(self):
        self.append(_row("other"))
        self.check()
        self.append(_row("other"))
        self.check()
        self.assertEqual(self.sweep.calls, 0)

    def test_partial_trailing_line_counted_once_on_completion(self):
        self.append(_row("other"))
        self.check()
        line = _row("merge")
        self.append(line[:10])
        self.check()
        self.assertEqual(self.sweep.calls, 0)
        self.append(line[10:])
        self.check()
        self.assertEqual(self.sweep.calls, 1)
        self.check()
        self.assertEqual(self.sweep.calls, 1)

    def test_baseline_ending_in_partial_line_is_read_later(self):
        self.append(_row("other") + '{"type": "merge"')
        self.check()
        self.assertEqual(self.sweep.calls, 0)
        self.append("}\n")
        self.check()
        self.assertEqual(self.sweep.calls, 1)

    def test_malformed_line_skipped_rest_still_counted(self):
        self.append(_row("other"))
        self.check()
        self.append("not json\n" + _row("merge"))
        self.check()
        self.assertEqual(self.sweep.calls, 1)

    def test_truncation_reads_from_zero(self):
        self.append(_row("other") * 5)
        self.check()
        self.ledger.write_text(_row("merge"), encoding="utf-8")
        self.check()
        self.assertEqual(self.sweep.calls, 1)

    def test_sweep_raising_does_not_escape_and_offset_advances(self):
        self.append(_row("other"))
        self.check()
        self.sweep = Counter(fail=True)
        self.append(_row("merge"))
        self.check()  # must not raise
        self.assertEqual(self.sweep.calls, 1)
        self.check()
        self.assertEqual(self.sweep.calls, 1)

    def test_missing_ledger_in_one_project_still_processes_other(self):
        other = Path(tempfile.mkdtemp())
        try:
            (other / LEDGER_RELPATH).parent.mkdir(parents=True, exist_ok=True)
            (other / LEDGER_RELPATH).write_text(_row("other"), encoding="utf-8")
            missing = self.root / "nope"
            self.check([missing, other])
            (other / LEDGER_RELPATH).open("a", encoding="utf-8").write(_row("merge"))
            self.check([missing, other])
            self.assertEqual(self.sweep.calls, 1)
        finally:
            import shutil
            shutil.rmtree(other, ignore_errors=True)

    def test_no_thread_started(self):
        self.append(_row("other"))
        self.check()
        before = threading.active_count()
        self.append(_row("merge"))
        self.check()
        self.assertEqual(threading.active_count(), before)


if __name__ == "__main__":
    unittest.main()
