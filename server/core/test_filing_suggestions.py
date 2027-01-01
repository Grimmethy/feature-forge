'''Tests for NotRegisteredError suggestions and project_for near-match hints (unittest; no live registry).'''
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server.core import filing

REGISTERED = [
    {"label": "agent-manager-chat-plugin-am", "repoRoot": "/x/agent-manager-chat-plugin-am",
     "pipelineDir": "/x/p", "domainsPath": "/x/d"},
]


class TestNearMatchSuggestions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self._tmp.name, "projects.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump([], f)
        patches = [
            mock.patch.object(filing, "projects_path", return_value=Path(path)),
            mock.patch.object(filing, "all_projects", return_value=REGISTERED),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_near_miss_suggests_registered_label(self):
        with self.assertRaises(filing.NotRegisteredError) as cm:
            filing.project_for("agent-manager-chat-plugin")
        self.assertIn("agent-manager-chat-plugin-am", cm.exception.suggestions)
        self.assertIn(" \u2014 Use agent-manager-chat-plugin-am", str(cm.exception))

    def test_unrelated_name_has_no_suggestions(self):
        with self.assertRaises(filing.NotRegisteredError) as cm:
            filing.project_for("zzz-unrelated")
        self.assertEqual(cm.exception.suggestions, [])
        self.assertNotIn("Use ", str(cm.exception))


class TestNotRegisteredErrorStr(unittest.TestCase):
    def test_empty_suggestions_equals_base_message(self):
        e = filing.NotRegisteredError("foo", suggestions=[])
        self.assertEqual(str(e), "foo is not a registered Agent Manager project (create it first)")

    def test_non_empty_suggestions_append_first(self):
        e = filing.NotRegisteredError("foo", suggestions=["foo-am", "foo-2"])
        self.assertTrue(str(e).endswith(" \u2014 Use foo-am"))

    def test_default_argument_keeps_old_callers_working(self):
        e = filing.NotRegisteredError("foo")
        self.assertEqual(e.suggestions, [])
        self.assertEqual(e.repo, "foo")


if __name__ == "__main__":
    unittest.main()
