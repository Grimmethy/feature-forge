"""Tests for server/core/manager_ledger.py: the per-feature manager ledger. Plain unittest, standard library only."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import manager_ledger as ml


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = "a-feature"
        (self.root / self.slug).mkdir()

    def file(self):
        return self.root / self.slug / "manager.jsonl"


class RowTests(Base):
    def test_rows_round_trip_in_order_with_a_time_and_every_kind(self):
        given = [
            {"kind": "piece", "key": "FF-1/1a", "stage": "drafting"},
            {"kind": "friction", "id": "F1", "waitsOn": "task-9", "state": "open"},
            {"kind": "hit", "id": "F1"},
            {"kind": "gate", "id": "G1", "gateKind": "switch", "evidence": "SHEPHERD_MODE is dry-run"},
            {"kind": "decision", "outcome": "WAIT", "evidence": ["state=drafting"]},
        ]
        written = [ml.append(self.slug, r, self.root, now=f"2026-11-30T10:00:0{i}.000Z") for i, r in enumerate(given)]
        got = ml.rows(self.slug, self.root)
        self.assertEqual(got, written)
        self.assertEqual([r["kind"] for r in got], ["piece", "friction", "hit", "gate", "decision"])
        self.assertEqual(got[0], {"at": "2026-11-30T10:00:00.000Z", "kind": "piece", "key": "FF-1/1a", "stage": "drafting"})
        self.assertTrue(ml.append(self.slug, {"kind": "piece", "key": "k", "stage": "s"}, self.root)["at"].endswith("Z"))
        self.assertEqual(self.file().read_text().count("\n"), 6)

    def test_a_row_that_must_not_be_written_is_refused_and_nothing_is_appended(self):
        bad = [None, {}, {"kind": "note"}, {"kind": "piece", "key": "k"}, {"kind": "friction", "id": "F1", "state": "fixed"}, {"kind": "friction", "state": "open"},
               {"kind": "hit"}, {"kind": "decision"}, {"kind": "gate", "id": "G1"}, {"kind": "gate", "gateKind": "switch"}, {"kind": "decision", "outcome": "WAIT", "evidence": "x" * 4000}]
        for row in bad:
            with self.assertRaises(ml.LedgerError, msg=repr(row)[:60]):
                ml.append(self.slug, row, self.root)
        self.assertFalse(self.file().exists())

    def test_a_corrupt_line_is_skipped_and_counted_not_raised(self):
        ml.append(self.slug, {"kind": "piece", "key": "a", "stage": "pending"}, self.root)
        with self.file().open("a") as f:
            f.write("{not json\n[1, 2]\n\n{\"kind\": \"unknown\"}\n")
        ml.append(self.slug, {"kind": "piece", "key": "b", "stage": "done"}, self.root)
        got, bad = ml.read(self.slug, self.root)
        self.assertEqual([r["key"] for r in got], ["a", "b"])
        self.assertEqual(bad, 3)

    def test_no_file_reads_as_empty(self):
        self.assertEqual(ml.read(self.slug, self.root), ([], 0))
        self.assertEqual(ml.friction_state(self.slug, self.root), [])

    def test_two_writers_never_interleave(self):
        def writer(tag):
            for i in range(200):
                ml.append(self.slug, {"kind": "decision", "outcome": tag, "evidence": [tag * 300, i]}, self.root)
        threads = [threading.Thread(target=writer, args=(t,)) for t in ("A", "B", "C")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        got, bad = ml.read(self.slug, self.root)
        self.assertEqual((len(got), bad), (600, 0))
        for r in got:
            self.assertEqual(r["evidence"][0], r["outcome"] * 300)        # a line holds one writer's row only


class FrictionTests(Base):
    def test_hits_are_counted_from_rows_not_stored(self):
        ml.append(self.slug, {"kind": "friction", "id": "F1", "waitsOn": "task-9", "state": "open", "hits": 99}, self.root)   # a stored number is ignored
        self.assertEqual(ml.friction_state(self.slug, self.root)[0]["hits"], 0)
        self.assertEqual(ml.add_hit(self.slug, "F1", self.root), 1)
        self.assertEqual(ml.add_hit(self.slug, "F1", self.root), 2)
        lines = [json.loads(l) for l in self.file().read_text().splitlines()]
        self.assertEqual([l["kind"] for l in lines], ["friction", "hit", "hit"])
        with self.file().open("a") as f:                                  # a row written by hand counts like any other: the file is the truth
            f.write(json.dumps({"at": "x", "kind": "hit", "id": "F1"}) + "\n")
        self.assertEqual(ml.friction_state(self.slug, self.root)[0]["hits"], 3)

    def test_the_newest_friction_row_gives_the_state_and_keeps_what_it_waits_on(self):
        ml.append(self.slug, {"kind": "friction", "id": "F1", "waitsOn": "task-9", "state": "open"}, self.root, now="t1")
        ml.append(self.slug, {"kind": "friction", "id": "F2", "state": "open"}, self.root, now="t2")
        ml.append(self.slug, {"kind": "friction", "id": "F1", "state": "merged"}, self.root, now="t3")
        ml.add_hit(self.slug, "F2", self.root)
        got = ml.friction_state(self.slug, self.root)
        self.assertEqual(got, [
            {"id": "F1", "waitsOn": "task-9", "state": "merged", "hits": 0, "since": "t1", "updated": "t3"},
            {"id": "F2", "waitsOn": None, "state": "open", "hits": 1, "since": "t2", "updated": "t2"},
        ])

    def test_a_hit_needs_its_friction_row_first(self):
        with self.assertRaises(ml.LedgerError):
            ml.add_hit(self.slug, "F9", self.root)
        self.assertFalse(self.file().exists())

    def test_premium_due_flips_at_the_third_hit_not_before_and_not_once_fixed(self):
        ml.append(self.slug, {"kind": "friction", "id": "F1", "state": "open"}, self.root)
        self.assertFalse(ml.premium_due(self.slug, "F1", self.root))
        ml.add_hit(self.slug, "F1", self.root)
        ml.add_hit(self.slug, "F1", self.root)
        self.assertFalse(ml.premium_due(self.slug, "F1", self.root))
        ml.add_hit(self.slug, "F1", self.root)
        self.assertTrue(ml.premium_due(self.slug, "F1", self.root))
        self.assertFalse(ml.premium_due(self.slug, "F2", self.root), "an unknown friction is never due")
        ml.append(self.slug, {"kind": "friction", "id": "F1", "state": "in-flight"}, self.root)
        self.assertTrue(ml.premium_due(self.slug, "F1", self.root))
        ml.append(self.slug, {"kind": "friction", "id": "F1", "state": "merged"}, self.root)
        self.assertFalse(ml.premium_due(self.slug, "F1", self.root), "a fix that merged no longer needs premium")

    def test_it_reports_only_it_never_sets_premium_or_touches_the_other_ledger(self):
        src = Path(ml.__file__).read_text()
        for word in ("urllib", "requests", "http", "subprocess", "time.sleep", "threading", ".manager-ledger.jsonl\")"):
            self.assertNotIn(word, src.replace("(manager.py's own write-ahead ledger)", "").replace("It does not touch .manager-ledger.jsonl", ""), word)
        ml.append(self.slug, {"kind": "piece", "key": "k", "stage": "s"}, self.root)
        self.assertEqual(sorted(p.name for p in (self.root / self.slug).iterdir()), ["manager.jsonl"])
        self.assertFalse((self.root / ".manager-ledger.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
