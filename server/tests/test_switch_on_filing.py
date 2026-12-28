"""Filing-path tests for the Switch-on check (unittest, stdlib only).

An item that says something starts off, with no Switch-on line, is refused by file_item before any task is written.
If the check itself raises, the item is still not filed and the error is reported as a FilingError.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server.core import filing, store
from server.core import switch_on_lint  # noqa: F401  (ensures the module is loaded for patching)

OFF_BY_DEFAULT = "- [ ] FF-1 Start a check\n  The new check is off by default.\n  Write check.py with tests.\n"
WITH_SWITCH_ON = ("- [ ] FF-1 Start a check\n  The new check is off by default.\n"
                  "  Switch-on: safe -> the owner when the first real record is checked.\n"
                  "  Write check.py with tests.\n")


def fake_runner(*args, **kwargs):
    raise AssertionError("filing.runner must not be called when the switch-on check refuses the item")


def fake_urlopen(*args, **kwargs):
    raise AssertionError("filing._urlopen must not be called when the switch-on check refuses the item")


def _restore_env(value):
    if value is None:
        os.environ.pop("FEATUREFORGE_PROJECTS", None)
    else:
        os.environ["FEATUREFORGE_PROJECTS"] = value


class SwitchOnFilingTests(unittest.TestCase):
    def setUp(self):
        saved_runner = filing.runner
        saved_urlopen = filing._urlopen
        saved_projects = os.environ.get("FEATUREFORGE_PROJECTS")
        self.addCleanup(setattr, filing, "runner", saved_runner)
        self.addCleanup(setattr, filing, "_urlopen", saved_urlopen)
        self.addCleanup(_restore_env, saved_projects)
        filing.runner = fake_runner
        filing._urlopen = fake_urlopen

    def _feature(self, tmp, checklist_text):
        root = Path(tmp) / "features"
        registry = Path(tmp) / "projects.json"
        registry.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline",
                                        "domainsPath": "/p/alpha-pipeline/d.json", "label": "alpha"}]))
        os.environ["FEATUREFORGE_PROJECTS"] = str(registry)
        slug = store.create_feature("Thing", "build a thing\nrepo: alpha", root)
        store.write_file(slug, "checklist.md", "# Checklist: Thing\n\n" + checklist_text, root)
        store.write_file(slug, "plan.md", "# Plan\n\nBuild it in two steps.", root)
        return slug, root

    def test_item_with_trigger_and_no_switch_on_line_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            slug, root = self._feature(tmp, OFF_BY_DEFAULT)
            with self.assertRaises(filing.FilingError) as ctx:
                filing.file_item(slug, "FF-1", root=root)
        self.assertIn("Switch-on", str(ctx.exception))
        self.assertIn("Switch-on: ask -> <who> when <event>", str(ctx.exception))

    def test_raising_check_leaves_item_unfiled_and_reports_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            slug, root = self._feature(tmp, OFF_BY_DEFAULT)
            with mock.patch("server.core.switch_on_lint.problems", side_effect=RuntimeError("boom")):
                with self.assertRaises(filing.FilingError) as ctx:
                    filing.file_item(slug, "FF-1", root=root)
        self.assertIn("switch-on check failed", str(ctx.exception))
        self.assertIn("boom", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
