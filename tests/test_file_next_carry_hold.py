"""file-next waits for the carry that replaced the previous item's task to merge (server/core/file_next.py).
Plain unittest, standard library only; the merge lookup, the next unit and the ledger are mocked, so no live queue is read."""
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from server.core import file_next  # noqa: E402

CARRY = "adhoc-carry-wiki-link-1797476154175"
UNIT = {"item": "FF-2", "piece": None, "key": "FF-2", "title": "Resolver"}


def archived(reason):
    return {"slug": "s", "item": "FF-1", "task": "adhoc-ff1-1797476000000", "label": "archived",
            "record": {"manualArchive": {"reason": reason}} if reason else {}}


class CarryHoldTests(unittest.TestCase):
    def decide(self, candidates, merged):
        with mock.patch.object(file_next, "managed_slugs", return_value=["s"]), \
             mock.patch.object(file_next.store, "list_features", return_value=[{"slug": "s"}]), \
             mock.patch.object(file_next, "next_unit", return_value=UNIT), \
             mock.patch.object(file_next, "_merged_task", side_effect=lambda tid, root: tid in merged), \
             mock.patch.object(file_next.manager_ledger, "append") as app:
            d = file_next.decide(candidates, None, env={})
        return d, app

    def test_previous_task_replaced_by_unmerged_carry_is_not_filed_and_is_held(self):
        d, app = self.decide([archived(f"replaced by {CARRY} by hand")], merged=set())
        self.assertIsNone(d)
        held = [c.args[1] for c in app.call_args_list]
        self.assertTrue(any(r.get("text") == f"filing held: waiting on carry {CARRY}" for r in held))

    def test_next_item_is_filed_once_the_carry_has_merged(self):
        d, app = self.decide([archived(f"replaced by {CARRY} by hand")], merged={CARRY})
        self.assertEqual((d["slug"], d["key"]), ("s", "FF-2"))
        released = [c.args[1] for c in app.call_args_list]
        self.assertTrue(any(r.get("text") == f"released: carry {CARRY} merged" for r in released))

    def test_hold_then_merge_releases_and_files_the_next_item(self):
        merged = set()
        candidates = [archived(f"replaced by {CARRY} by hand")]
        with mock.patch.object(file_next, "managed_slugs", return_value=["s"]), \
             mock.patch.object(file_next.store, "list_features", return_value=[{"slug": "s"}]), \
             mock.patch.object(file_next, "next_unit", return_value=UNIT), \
             mock.patch.object(file_next, "_merged_task", side_effect=lambda tid, root: tid in merged), \
             mock.patch.object(file_next.manager_ledger, "append") as app:
            first = file_next.decide(candidates, None, env={})
            self.assertIsNone(first)
            merged.add(CARRY)
            second = file_next.decide(candidates, None, env={})
        self.assertEqual((second["slug"], second["key"]), ("s", "FF-2"))
        texts = [c.args[1].get("text") for c in app.call_args_list]
        self.assertIn(f"filing held: waiting on carry {CARRY}", texts)
        self.assertIn(f"released: carry {CARRY} merged", texts)
        self.assertLess(texts.index(f"filing held: waiting on carry {CARRY}"),
                        texts.index(f"released: carry {CARRY} merged"))

    def test_archive_reason_that_is_not_a_carry_files_as_before(self):
        d, app = self.decide([archived("duplicate of another task")], merged=set())
        self.assertEqual(d["key"], "FF-2")
        app.assert_not_called()

    def test_no_archive_reason_files_as_before(self):
        d, app = self.decide([archived(None)], merged=set())
        self.assertEqual(d["key"], "FF-2")


if __name__ == "__main__":
    unittest.main()
