"""Tests for status.sync: the registry-unreadable fallback plus each branch of sync() with exact-value assertions."""
import json
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from . import checklist, filing, grill, status, store


class TestSyncRegistryUnreadable(unittest.TestCase):
    """sync() with filing.all_projects raising FilingError, all external reads stubbed."""

    def test_registry_unreadable_marks_missing_and_logs_cause(self):
        units = [("FF-1", {}, None, {"task": "T1", "comments": ""})]
        with mock.patch.object(store, "read_file", return_value=""), \
             mock.patch.object(checklist, "parse", return_value=[]), \
             mock.patch.object(status, "_units", return_value=units), \
             mock.patch.object(grill, "target_repo", return_value={"name": "proj"}), \
             mock.patch.object(filing, "all_projects", side_effect=filing.FilingError("registry boom")):
            with self.assertLogs(level="WARNING") as cm:
                out = status.sync("feature-x")

        self.assertEqual(
            out["states"]["FF-1"],
            {"state": "missing", "status": "", "reason": "registry_unreadable"},
        )
        self.assertEqual(out["ticked"], [])
        self.assertTrue(any("registry boom" in line for line in cm.output), cm.output)
        self.assertTrue(all(line.startswith("WARNING:") for line in cm.output), cm.output)


class TestSyncBranches(unittest.TestCase):
    """One test per branch of sync(). Every external read and helper is stubbed; files go only to a temp directory."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.project = {"label": "proj", "pipelineDir": self.root}

    def tearDown(self):
        self._tmp.cleanup()

    def _item(self):
        return {"id": "FF-1", "ticked": False, "meta": {}, "dirty": False}

    def _sync(self, units, *, dry_run=False, stamp=None, find=None, classify=None,
              when=None, filed=None, render="RENDERED"):
        stack = ExitStack()
        with stack:
            stack.enter_context(mock.patch.object(store, "read_file", return_value=""))
            stack.enter_context(mock.patch.object(checklist, "parse", return_value=[]))
            stack.enter_context(mock.patch.object(checklist, "render", return_value=render))
            stack.enter_context(mock.patch.object(status, "_units", return_value=units))
            target = stack.enter_context(mock.patch.object(grill, "target_repo", return_value={"name": "proj"}))
            stack.enter_context(mock.patch.object(filing, "all_projects", return_value=[self.project]))
            stack.enter_context(mock.patch.object(status.delivering_ref, "build_index", return_value={}))
            stack.enter_context(mock.patch.object(status, "_parse_stamp", return_value=stamp))
            find_mock = stack.enter_context(mock.patch.object(
                status, "_find_in_projects",
                return_value=find if find is not None else (
                    "done", {"id": "T1", "status": "done"}, self.project)))
            stack.enter_context(mock.patch.object(
                status, "_classify",
                return_value=classify if classify is not None else ("done", "merged ok", "2026-01-01T00:00:00Z", "merged")))
            stack.enter_context(mock.patch.object(status, "_replacement", return_value=None))
            stack.enter_context(mock.patch.object(status, "_archive_rule", return_value=None))
            stack.enter_context(mock.patch.object(status, "chain_steps", return_value=[]))
            stack.enter_context(mock.patch.object(status, "_when", return_value=when))
            stack.enter_context(mock.patch.object(status, "_filed_at", return_value=filed))
            write = stack.enter_context(mock.patch.object(store, "write_file"))
            out = status.sync("feature-x", self.root, dry_run=dry_run)
        self._target_mock = target
        self._find_mock = find_mock
        return out, write

    def test_empty_checklist_returns_empty_result_and_writes_nothing(self):
        out, write = self._sync([])
        self.assertEqual(out, {"ticked": [], "states": {}, "ticked_by_reason": {}})
        write.assert_not_called()
        self._target_mock.assert_not_called()

    def test_unregistered_stamp_marks_missing_and_skips_lookup(self):
        units = [("FF-1", self._item(), None, {"task": "T1", "comments": "x"})]
        out, write = self._sync(units, stamp="ghost")
        self.assertEqual(
            out["states"]["FF-1"],
            {"state": "missing", "status": "", "reason": "stamp_unregistered"},
        )
        self.assertEqual(out["ticked"], [])
        self._find_mock.assert_not_called()
        write.assert_not_called()

    def test_task_in_no_pipeline_marks_not_in_any_pipeline(self):
        units = [("FF-1", self._item(), None, {"task": "T1", "comments": ""})]
        out, write = self._sync(units, find=(None, None, None))
        self.assertEqual(
            out["states"]["FF-1"],
            {"state": "missing", "status": "", "reason": "not_in_any_pipeline"},
        )
        self.assertEqual(out["ticked"], [])
        write.assert_not_called()

    def test_merged_item_ticks_records_state_and_writes_checklist(self):
        item = self._item()
        units = [("FF-1", item, None, {"task": "T1", "comments": ""})]
        out, write = self._sync(units)
        self.assertEqual(
            out["states"]["FF-1"],
            {"state": "done", "status": "done", "reason": "merged ok"},
        )
        self.assertEqual(out["ticked"], ["FF-1"])
        self.assertEqual(out["ticked_by_reason"], {"merged": 1})
        self.assertTrue(item["ticked"])
        self.assertEqual(item["meta"], {"merged": "2026-01-01T00:00:00Z"})
        write.assert_called_once_with("feature-x", "checklist.md", "RENDERED", self.root)
        rows = [json.loads(line) for line in (self.root / ".timing.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["item"], rows[0]["task"], rows[0]["repo"]), ("FF-1", "T1", "proj"))

    def test_dry_run_reports_tick_but_writes_nothing(self):
        item = self._item()
        units = [("FF-1", item, None, {"task": "T1", "comments": ""})]
        out, write = self._sync(units, dry_run=True)
        self.assertEqual(out["ticked"], ["FF-1"])
        self.assertEqual(out["ticked_by_reason"], {"merged": 1})
        write.assert_not_called()
        self.assertFalse((self.root / ".timing.jsonl").exists())

    def test_took_minutes_is_merge_time_minus_filed_time(self):
        item = self._item()
        units = [("FF-1", item, None, {"task": "T1", "comments": ""})]
        filed = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
        merged = filed + timedelta(minutes=90)
        out, _ = self._sync(units, when=merged, filed=filed)
        self.assertEqual(item["meta"]["took"], "90")
        self.assertEqual(item["meta"]["merged"], "2026-01-01T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
