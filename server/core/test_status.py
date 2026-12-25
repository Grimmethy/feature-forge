"""Tests for status.sync's registry-unreadable fallback: every unit is marked missing and the cause is logged."""
import unittest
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


if __name__ == "__main__":
    unittest.main()
