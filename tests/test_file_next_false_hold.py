"""file-next is not held by a piece that was never built, sees a replacement that was archived after its merge, and records a hold once.
Plain unittest, standard library only; everything is read and written under a temporary folder."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from server.core import file_next, manager_ledger  # noqa: E402

OWN = "adhoc-ff1-1797476000000"
CARRY = "adhoc-carry-wiki-link-1797476154175"
PIECE = "HUB0070-04-test-the-diffequal-term"
RETIRED = f"hub worker: the first piece that is not built ({PIECE}) is still blocked after 2 automatic attempt(s); the hub is retired"
UNIT = {"item": "FF-2", "piece": None, "key": "FF-2", "title": "Resolver"}


def archived(reason):
    return {"slug": "s", "item": "FF-1", "task": OWN, "label": "archived", "record": {"manualArchive": {"reason": reason}}}


class CarryIdsTests(unittest.TestCase):
    def test_the_unbuilt_piece_of_a_retired_hub_is_not_waited_for(self):
        self.assertEqual(file_next._carry_ids(archived(RETIRED)), [])

    def test_the_re_filed_goal_named_beside_it_is_still_waited_for(self):
        reason = f"hub worker: goal re-filed as {CARRY}; the first piece that is not built ({PIECE}) is blocked"
        self.assertEqual(file_next._carry_ids(archived(reason)), [CARRY])

    def test_the_record_itself_is_left_as_it_was(self):
        c = archived(RETIRED)
        file_next._carry_ids(c)
        self.assertEqual(c["record"]["manualArchive"]["reason"], RETIRED)


class DecideTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        (self.root / "s").mkdir(parents=True)
        self.done = Path(tmp.name) / "pipeline" / "queue" / "done"
        self.done.mkdir(parents=True)
        projects = [{"label": "p", "pipelineDir": str(self.done.parents[1])}]
        for patcher in (mock.patch.object(file_next, "managed_slugs", return_value=["s"]),
                        mock.patch.object(file_next.store, "list_features", return_value=[{"slug": "s"}]),
                        mock.patch.object(file_next, "next_unit", return_value=UNIT),
                        mock.patch.object(file_next.filing, "all_projects", return_value=projects)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def decide(self, reason):
        return file_next.decide([archived(reason)], self.root, env={})

    def events(self):
        return [r["event"] for r in manager_ledger.rows("s", self.root)]

    def merged_record(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{CARRY}.json").write_text(json.dumps({"id": CARRY, "mergedAt": "2026-12-01T00:00:00Z"}), encoding="utf-8")

    def test_a_retired_hub_does_not_hold_the_next_item(self):
        self.assertEqual(self.decide(RETIRED)["key"], "FF-2")
        self.assertEqual(self.events(), [])

    def test_a_hold_is_recorded_once_however_often_it_is_judged(self):
        for _ in range(3):
            self.assertIsNone(self.decide(f"replaced by {CARRY}"))
        self.assertEqual(self.events(), ["held"])

    def test_the_release_is_recorded_once(self):
        self.assertIsNone(self.decide(f"replaced by {CARRY}"))
        self.merged_record(self.done)
        for _ in range(3):
            self.assertEqual(self.decide(f"replaced by {CARRY}")["key"], "FF-2")
        self.assertEqual(self.events(), ["held", "released"])

    def test_a_replacement_archived_after_its_merge_counts_as_merged(self):
        self.merged_record(self.done / "_archived" / "2026-12")
        self.assertEqual(self.decide(f"replaced by {CARRY}")["key"], "FF-2")

    def test_an_archived_replacement_without_a_merge_still_holds(self):
        folder = self.done / "_archived" / "2026-12"
        folder.mkdir(parents=True)
        (folder / f"{CARRY}.json").write_text(json.dumps({"id": CARRY}), encoding="utf-8")
        self.assertIsNone(self.decide(f"replaced by {CARRY}"))


if __name__ == "__main__":
    unittest.main()
