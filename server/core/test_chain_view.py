"""The steps of a task that was cut into a chain are listed for its checklist row."""
import json
import tempfile
import unittest
from pathlib import Path

from server.core import status


class ChainStepsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pipe = Path(tmp.name)
        for s in ("adhoc", "done"):
            (self.pipe / "queue" / s).mkdir(parents=True)

    def put(self, state, task_id, **rec):
        (self.pipe / "queue" / state / f"{task_id}.json").write_text(json.dumps(dict(rec, id=task_id)))

    def test_steps_come_first_to_last_and_ordinary_dependencies_are_left_out(self):
        self.put("done", "other", title="Unrelated", promptContext={})
        self.put("done", "s1", title="Step one", dependsOn=["other"], mergedAt="2026-12-14T00:00:00Z", promptContext={"decomposedFrom": "req"})
        self.put("adhoc", "s2", title="Step two", dependsOn=["s1"], promptContext={"decomposedFrom": "req"})
        steps = status.chain_steps("req", {"dependsOn": ["s2"]}, str(self.pipe))
        self.assertEqual([s["title"] for s in steps], ["Step one", "Step two"])
        self.assertTrue(all(s["state"] for s in steps))

    def test_a_task_with_no_chain_lists_nothing(self):
        self.put("done", "other", title="Unrelated", promptContext={})
        self.assertEqual(status.chain_steps("req", {"dependsOn": ["other", "gone"]}, str(self.pipe)), [])
        self.assertEqual(status.chain_steps("req", {}, str(self.pipe)), [])


if __name__ == "__main__":
    unittest.main()
