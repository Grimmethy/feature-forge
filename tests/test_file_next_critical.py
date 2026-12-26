"""Critical features are fed first, never held by a milestone label, and get every ready unit (owner 2026-12-26). Plain unittest, no network."""
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))
from test_file_next import FeedBase
from test_manager import NOW
from server.core import file_next, filing, manager, store

HELD = "- [ ] FF-1 One <!-- -->\n  Milestone 1: out\n- [ ] FF-2 Two <!-- -->\n- [ ] FF-3 Three <!-- deps: FF-2 -->\n"


def answer(items):
    return lambda *a, **k: io.BytesIO(json.dumps({"items": items}).encode())


class CriticalTests(FeedBase):
    def cand(self, label="pending"):
        return {"slug": self.slug, "item": "FF-9", "task": "t", "label": label, "record": {}, "meta": {}, "filed": None}

    def decide(self, critical, cands=(), seen=frozenset()):
        return file_next.decide(list(cands), self.root, seen=seen, critical=critical)

    def test_a_later_or_out_label_does_not_hold_a_critical_feature_and_still_holds_the_others(self):
        self.checklist(HELD)
        self.assertEqual(self.decide([self.slug])["key"], "FF-1")
        self.assertEqual(self.decide([])["key"], "FF-2")

    def test_a_critical_feature_is_fed_while_a_task_of_it_is_moving(self):
        self.checklist(HELD)
        self.assertEqual(self.decide([self.slug], [self.cand()])["key"], "FF-1")
        self.assertIsNone(self.decide([], [self.cand()]))

    def test_a_decided_unit_does_not_stop_the_next_ready_one_and_a_dependency_still_does(self):
        self.checklist(HELD)
        seen = {(self.slug, "FF-1", "", "file-next")}
        self.assertEqual(self.decide([self.slug], seen=seen)["key"], "FF-2")
        self.assertIsNone(self.decide([self.slug], seen=seen | {(self.slug, "FF-2", "", "file-next")}), "FF-3 waits for FF-2")

    def test_pieces_of_a_held_item_are_filed_one_after_another(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Milestone 1: later\n  - [ ] 1a First <!-- -->\n  - [ ] 1b Second <!-- -->\n")
        self.assertEqual(self.decide([self.slug])["key"], "FF-1/1a")
        self.assertEqual(self.decide([self.slug], seen={(self.slug, "FF-1/1a", "", "file-next")})["key"], "FF-1/1b")

    def test_an_unmerged_carry_still_holds_a_critical_feature(self):
        self.checklist(HELD)
        with mock.patch.object(file_next, "_unmerged_carry", return_value="carry-1"):
            self.assertIsNone(self.decide([self.slug], [self.cand("archived")]))

    def test_the_critical_feature_comes_first_and_the_order_file_is_not_rewritten(self):
        os.environ.pop("FEATUREFORGE_MANAGED_FEATURES", None)
        store.create_feature("Another thing", "", self.root)
        other = next(f["slug"] for f in store.list_features(self.root) if f["slug"] != self.slug)
        store.write_file(other, "checklist.md", store.read_file(self.slug, "checklist.md", self.root).split("\n")[0] + "\n\n- [ ] FF-1 Other <!-- -->\n", self.root)
        self.checklist(HELD)
        store.write_order(self.root, [other, self.slug])
        path = Path(self.root) / store.ORDER_FILE
        before = path.read_bytes()
        with mock.patch.object(file_next.grill, "target_repo", return_value={"name": "demo"}), \
             mock.patch.object(filing, "open_foreign_prereqs", return_value=[]):
            self.assertEqual(self.decide([])["slug"], other)
            self.assertEqual(self.decide([self.slug])["slug"], self.slug)
        self.assertEqual(path.read_bytes(), before)


class CriticalListTests(FeedBase):
    def test_only_features_are_taken_in_list_order(self):
        rows = [{"type": "feature", "id": "b"}, {"type": "task", "id": "t"}, {"type": "feature", "id": "a"}, "x", {"type": "feature"}]
        with mock.patch.object(filing, "_urlopen", answer(rows)):
            self.assertEqual(file_next.critical_slugs(), ["b", "a"])

    def test_no_answer_or_a_strange_one_is_none(self):
        for fake in (mock.Mock(side_effect=OSError("down")), lambda *a, **k: io.BytesIO(b"[]"), lambda *a, **k: io.BytesIO(b"<html>")):
            with mock.patch.object(filing, "_urlopen", fake):
                self.assertIsNone(file_next.critical_slugs())

    def test_a_tick_with_no_answer_says_so_and_files_in_the_saved_order(self):
        self.checklist(HELD)
        with mock.patch.object(file_next, "critical_slugs", return_value=None):
            r = manager.tick(self.root, NOW, "dry-run")
            manager.tick(self.root, NOW, "dry-run")
        self.assertEqual(r["item"], "FF-2")
        self.assertEqual([x["kind"] for x in self.ledger() if x["outcome"] == "critical-unavailable"], ["intent", "result"], "once per window")

    def test_a_drain_reads_the_list_once_and_decides_every_ready_unit(self):
        self.checklist(HELD)
        with mock.patch.object(file_next, "critical_slugs", return_value=[self.slug]) as read:
            manager.drain(self.root, now=NOW, run_mode="dry-run")
        self.assertEqual(read.call_count, 1)
        self.assertEqual([r["item"] for r in self.fed()], ["FF-1", "FF-2"])


if __name__ == "__main__":
    unittest.main()
