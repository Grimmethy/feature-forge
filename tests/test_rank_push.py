"""Tests for server/core/rank_push.py: the push of the owner's feature order to Agent Manager and its recorded state. No network: filing._urlopen is faked."""
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, rank_push, store

NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


class RankPushTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        for title in ("Cherry", "Apple", "Banana"):
            store.create_feature(title, "x", self.root)
        store.write_order(self.root, ["cherry", "banana", "apple"])
        self.posts, self.fail = [], False

        def fake_open(req, timeout=None):
            self.posts.append((req.full_url, json.loads(req.data.decode())))
            if self.fail:
                raise OSError("connection refused")
            return io.BytesIO(b'{"ok": true, "count": 3}')
        saved = filing._urlopen
        filing._urlopen = fake_open
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))

    def test_before_any_push_the_state_says_never_pushed(self):
        self.assertEqual(rank_push.state(self.root), {"synced": False, "at": None, "count": 0, "error": "never pushed"})
        (self.root / rank_push.STATE_FILE).write_text("{broken")
        self.assertEqual(rank_push.state(self.root)["error"], "never pushed")

    def test_a_push_sends_the_whole_rank_map_to_the_feature_rank_route_and_records_synced(self):
        got = rank_push.push(self.root, NOW)
        self.assertEqual(len(self.posts), 1)
        url, body = self.posts[0]
        self.assertTrue(url.endswith("/api/feature-rank"), url)
        self.assertEqual(body, {"cherry": 1, "banana": 2, "apple": 3})
        self.assertEqual(got, {"synced": True, "at": "2026-11-30T12:00:00Z", "count": 3, "error": None})
        self.assertEqual(rank_push.state(self.root), got)

    def test_a_done_feature_is_not_in_the_pushed_map_and_the_ranks_close_up(self):
        store.write_file("banana", "checklist.md", "# Checklist\n\n- [x] FF-1 Only item <!-- deps: -->\n", self.root)
        rank_push.push(self.root, NOW)
        self.assertEqual(self.posts[0][1], {"cherry": 1, "apple": 2})

    def test_a_failed_push_never_raises_records_the_error_and_a_later_push_clears_it(self):
        self.fail = True
        got = rank_push.push(self.root, NOW)
        self.assertEqual((got["synced"], got["count"]), (False, 3))
        self.assertIn("connection refused", got["error"])
        self.assertEqual(rank_push.state(self.root), got)
        self.assertEqual(store.read_order(self.root), ["cherry", "banana", "apple"])        # the saved order is untouched
        self.fail = False
        self.assertEqual(rank_push.push(self.root, NOW), {"synced": True, "at": "2026-11-30T12:00:00Z", "count": 3, "error": None})

    def test_with_no_ranked_feature_nothing_is_sent_and_the_state_says_why(self):
        empty = self.root.parent / "none"
        got = rank_push.push(empty, NOW)
        self.assertEqual(self.posts, [])
        self.assertEqual((got["synced"], got["count"], got["error"]), (False, 0, "nothing to send: no feature has been placed in the order"))

    def test_only_placed_features_are_sent_a_feature_the_order_does_not_name_has_no_rank(self):
        store.write_order(self.root, ["banana"])
        got = rank_push.push(self.root, NOW)
        self.assertEqual(self.posts[-1][1], {"banana": 1})
        self.assertEqual((got["synced"], got["count"]), (True, 1))
        (self.root / store.ORDER_FILE).unlink()
        self.posts.clear()
        got = rank_push.push(self.root, NOW)                      # features exist, none is placed: nothing goes out
        self.assertEqual(self.posts, [])
        self.assertEqual((got["synced"], got["error"]), (False, "nothing to send: no feature has been placed in the order"))


if __name__ == "__main__":
    unittest.main()
