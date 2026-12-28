"""Tests for server/core/manager.py:_recent: one corrupt ledger line must not hide the intents after it. Plain unittest, standard library only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import manager as m

NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


def intent(task, at=None):
    return {"kind": "intent", "at": (at or NOW - timedelta(hours=1)).isoformat(), "slug": "s", "item": "i", "task": task, "outcome": "tick"}


class RecentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / ".manager-ledger.jsonl"

    def write(self, lines):
        self.file.write_text("".join(l + "\n" for l in lines), encoding="utf-8")

    def test_a_non_json_line_between_two_intents_keeps_both(self):
        self.write([json.dumps(intent("T1")), "{not json", json.dumps(intent("T2"))])
        self.assertEqual(m._recent(self.root, NOW), {("s", "i", "T1", "tick"), ("s", "i", "T2", "tick")})

    def test_an_unparseable_at_between_two_intents_keeps_the_later_one(self):
        bad = dict(intent("T1"), at="not-a-time")
        self.write([json.dumps(intent("T0")), json.dumps(bad), json.dumps(intent("T2"))])
        seen = m._recent(self.root, NOW)
        self.assertIn(("s", "i", "T2", "tick"), seen)
        self.assertIn(("s", "i", "T0", "tick"), seen)
        self.assertNotIn(("s", "i", "T1", "tick"), seen)

    def test_a_non_dict_json_line_does_not_stop_the_read(self):
        self.write([json.dumps(intent("T1")), "[]", json.dumps(intent("T2"))])
        self.assertEqual({t for (_, _, t, _) in m._recent(self.root, NOW)}, {"T1", "T2"})

    def test_a_missing_ledger_returns_an_empty_set(self):
        self.assertFalse(self.file.exists())
        self.assertEqual(m._recent(self.root, NOW), set())

    def test_an_intent_older_than_the_window_is_not_seen(self):
        old = intent("OLD", at=NOW - timedelta(hours=m.DEDUP_HOURS + 1))
        self.write([json.dumps(old), json.dumps(intent("NEW"))])
        self.assertEqual({t for (_, _, t, _) in m._recent(self.root, NOW)}, {"NEW"})


if __name__ == "__main__":
    unittest.main()
