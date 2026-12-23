"""Tests for server/core/rank_changes.py: today_moves and undo_move.

Uses unittest (matching existing test style in this repo). Each test has its
own temp directory via tempfile.TemporaryDirectory; no test touches live
systems or the network.
"""
import json
import logging
import os
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure the repo root is on sys.path so ``server.core.rank_changes`` imports.
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.core import rank_changes  # noqa: E402


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _today_str() -> str:
    return _now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")


def _yesterday_str() -> str:
    return (_now_utc() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _two_days_ago_str() -> str:
    return (_now_utc() - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")


class TestTodayMoves(unittest.TestCase):
    """Verify today_moves filters by date and orders newest-first."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.moves_file = self.tmp / "feature-rank-moves.jsonl"

    def test_returns_empty_list_when_file_missing(self):
        """Missing file -> [] (no crash, logged warning)."""
        result = rank_changes.today_moves("/nonexistent/path/to/moves.jsonl")
        self.assertEqual(result, [])

    def test_returns_empty_list_when_file_unreadable(self):
        """Unreadable file -> [] (logged warning with filename)."""
        _write_jsonl(self.moves_file, [{"timestamp": _today_str(), "entry_id": "x"}])
        os.chmod(self.moves_file, 0o000)
        # Reading as the current user should fail.
        result = rank_changes.today_moves(str(self.moves_file))
        self.assertEqual(result, [])
        # Restore perms so Cleanup can remove the file.
        os.chmod(self.moves_file, 0o644)

    def test_filters_to_today_and_orders_newest_first(self):
        """Only today's entries returned, sorted newest-first by timestamp."""
        today = _now_utc().date()

        def _at(hour):
            return datetime(today.year, today.month, today.day, hour, 0, 0, tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

        today_morning = _at(1)
        today_noon = _at(2)
        today_evening = _at(3)
        yesterday = _yesterday_str()
        two_days_ago = _two_days_ago_str()
        records = [
            {"timestamp": today_morning, "entry_id": "entry-A"},
            {"timestamp": today_noon, "entry_id": "entry-B"},
            {"timestamp": today_evening, "entry_id": "entry-C"},
            {"timestamp": yesterday, "entry_id": "entry-D"},
            {"timestamp": yesterday, "entry_id": "entry-E"},
            {"timestamp": two_days_ago, "entry_id": "entry-F"},
        ]
        _write_jsonl(self.moves_file, records)

        result = rank_changes.today_moves(str(self.moves_file))
        self.assertEqual(len(result), 3)
        ids = [r["entry_id"] for r in result]
        self.assertEqual(ids, ["entry-C", "entry-B", "entry-A"])
        for r in result:
            self.assertIn("entry_id", r)
            self.assertIn("timestamp", r)

    def test_skips_malformed_lines(self):
        """Malformed JSONL lines are silently skipped."""
        now = _now_utc()
        ts_good = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ts_also_good = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = [
            json.dumps({"timestamp": ts_good, "entry_id": "good"}),
            "not valid json\n",
            json.dumps({"timestamp": ts_also_good, "entry_id": "also-good"}),
            "{missing_brace",
        ]
        with open(self.moves_file, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        result = rank_changes.today_moves(str(self.moves_file))
        self.assertEqual(len(result), 2)
        ids = [r["entry_id"] for r in result]
        self.assertEqual(ids, ["also-good", "good"])

    def test_empty_file_returns_empty_list(self):
        """An empty JSONL file yields []."""
        self.moves_file.write_text("")
        result = rank_changes.today_moves(str(self.moves_file))
        self.assertEqual(result, [])


class TestUndoMove(unittest.TestCase):
    """Verify undo_move success and failure paths with stub callables."""

    def test_success_posts_order_and_creates_pin(self):
        """On success: returns status dict, fetch_fn and create_pin_fn called."""
        calls: list[tuple] = []

        def fetch_fn(entry_id, old_rank):
            calls.append(("fetch", entry_id, old_rank))
            return {"status": "ok"}

        def create_pin_fn(note, entry_id, body, assignee):
            calls.append(("pin", note, entry_id, body, assignee))
            return {"status": "ok"}

        result = rank_changes.undo_move(
            "entry-X", 3,
            fetch_fn=fetch_fn, create_pin_fn=create_pin_fn
        )
        self.assertEqual(result, {
            "status": "success",
            "entry_id": "entry-X",
            "note": "owner undo",
        })
        self.assertEqual(calls, [
            ("fetch", "entry-X", 3),
            ("pin", "owner undo", "entry-X", "", ""),
        ])

    def test_failure_on_fetch_returns_error_status(self):
        """If fetch_fn raises, undo_move returns {status: error, ...}."""
        def fetch_fn(entry_id, old_rank):
            raise RuntimeError("order not found")

        def create_pin_fn(note, entry_id, body, assignee):
            raise AssertionError("create_pin_fn should not be called after fetch failure")

        result = rank_changes.undo_move(
            "entry-X", 3,
            fetch_fn=fetch_fn, create_pin_fn=create_pin_fn
        )
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["entry_id"], "entry-X")
        self.assertIn("order not found", result["error"])


class TestUndoMoveDefaultFns(unittest.TestCase):
    """Verify that undo_move without wired callables returns error status."""

    def test_without_wired_fns_returns_error_status(self):
        """Default fetch_fn raises RuntimeError, caught and returned as status dict."""
        result = rank_changes.undo_move("entry-X", 3)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["entry_id"], "entry-X")
        self.assertIn("fetch_fn not configured", result["error"])


class TestLoggingOnMissingFile(unittest.TestCase):
    """Verify that missing-file path logs a warning (not just returns [])."""

    def test_missing_file_logs_warning(self):
        """Missing file -> warning logged with the path."""
        with self.assertLogs("server.core.rank_changes", level="WARNING") as cm:
            rank_changes.today_moves("/nonexistent/path/to/moves.jsonl")
        self.assertTrue(any("moves file not found" in msg for msg in cm.output))


class TestUndoRoute(unittest.TestCase):
    # POST /api/rank-changes/undo: input is validated before undo_move runs.

    def setUp(self):
        from flask import Flask
        from server.routes import rank_changes as route_mod
        self.app = Flask(__name__)
        self.app.register_blueprint(route_mod.bp)
        self.client = self.app.test_client()
        patcher = unittest.mock.patch(
            'server.routes.rank_changes.undo_move',
            return_value={'status': 'success', 'entry_id': 'entry-X', 'note': 'owner undo'},
        )
        self.undo_mock = patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, payload):
        return self.client.post('/api/rank-changes/undo', json=payload)

    def test_good_undo_returns_status_entry_id_and_note(self):
        resp = self._post({'entry_id': 'entry-X', 'old_rank': 3})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {'status': 'success', 'entry_id': 'entry-X', 'note': 'owner undo'})
        self.undo_mock.assert_called_once_with('entry-X', 3)

    def test_missing_entry_id_is_refused(self):
        resp = self._post({'old_rank': 3})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()['status'], 'error')
        self.undo_mock.assert_not_called()

    def test_missing_old_rank_is_refused(self):
        resp = self._post({'entry_id': 'entry-X'})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()['status'], 'error')
        self.undo_mock.assert_not_called()

    def test_non_string_entry_id_is_refused(self):
        resp = self._post({'entry_id': 123, 'old_rank': 2})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()['status'], 'error')
        self.undo_mock.assert_not_called()

    def test_non_whole_number_old_rank_is_refused(self):
        resp = self._post({'entry_id': 'entry-X', 'old_rank': 'abc'})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()['status'], 'error')
        self.undo_mock.assert_not_called()

    def test_numeric_string_old_rank_is_accepted_as_int(self):
        resp = self._post({'entry_id': 'entry-X', 'old_rank': '3'})
        self.assertEqual(resp.status_code, 200)
        self.undo_mock.assert_called_once_with('entry-X', 3)

    def test_boolean_old_rank_is_refused(self):
        for value in (True, False):
            with self.subTest(value=value):
                resp = self._post({'entry_id': 'entry-X', 'old_rank': value})
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.get_json()['status'], 'error')
        self.undo_mock.assert_not_called()

    def test_non_object_body_is_refused(self):
        resp = self._post([])
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()['status'], 'error')
        self.undo_mock.assert_not_called()

    def test_undo_failure_reaches_caller_as_error(self):
        failure = {'status': 'error', 'entry_id': 'entry-X', 'error': 'order not found'}
        self.undo_mock.return_value = failure
        resp = self._post({'entry_id': 'entry-X', 'old_rank': 3})
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.get_json(), failure)

    def test_route_is_registered_on_app(self):
        rules = [r for r in self.app.url_map.iter_rules() if r.rule == '/api/rank-changes/undo']
        self.assertEqual(len(rules), 1)
        self.assertIn('POST', rules[0].methods)


if __name__ == "__main__":
    unittest.main()
