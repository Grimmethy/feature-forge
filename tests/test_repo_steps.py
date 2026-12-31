"""Repo page steps: GET /api/features/<slug>/repo derives the steps (server/core/derive_steps.py) on each request, and web/index.html
shows the Create repo control while steps remain. Test client and static file reads only: no network, no real repos."""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server.app as app_mod  # noqa: E402
from server.app import create_app  # noqa: E402
from server.core import grill, repo_create, store  # noqa: E402

PAGE = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")


class RepoStepsRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repos = Path(self.tmp.name)
        for p in (
            mock.patch.object(store, "feature_dir", lambda *a, **k: None),
            mock.patch.object(store, "read_file", lambda *a, **k: ""),
            mock.patch.object(grill, "repos_root", lambda: self.repos),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.client = create_app(self.repos).test_client()

    def _get(self, name, exists, registered):
        target = {"name": name, "exists": exists}
        with mock.patch.object(grill, "target_repo", lambda slug, root: dict(target)), \
                mock.patch.object(repo_create, "_registered_names", lambda: {name} if registered else set()):
            return self.client.get("/api/features/demo/repo")

    def test_folder_exists_unregistered_shows_both_steps(self):
        r = self._get("tool", True, False)
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(j["status"], "steps-remain")
        self.assertEqual([s["id"] for s in j["steps"]], ["register", "pipeline"])
        self.assertTrue(all(s["done"] is False for s in j["steps"]))

    def test_partly_done_marks_the_done_step(self):
        r = self._get("tool", True, True)
        j = r.get_json()
        self.assertEqual(j["status"], "steps-remain")
        done = {s["id"]: s["done"] for s in j["steps"]}
        self.assertEqual(done, {"register": True, "pipeline": False})

    def test_complete_when_registered_and_pipeline_present(self):
        pipeline = self.repos / "tool-pipeline"
        pipeline.mkdir()
        (pipeline / "task-domains.json").write_text("{}", encoding="utf-8")
        j = self._get("tool", True, True).get_json()
        self.assertEqual(j["status"], "complete")
        self.assertTrue(all(s["done"] for s in j["steps"]))

    def test_pipeline_folder_without_marker_is_not_done(self):
        pipeline = self.repos / "tool-pipeline"
        pipeline.mkdir()
        (pipeline / "README.md").write_text("hi", encoding="utf-8")
        j = self._get("tool", True, False).get_json()
        self.assertEqual(j["status"], "steps-remain")
        done = {s["id"]: s["done"] for s in j["steps"]}
        self.assertEqual(done, {"register": False, "pipeline": False})

    def test_steps_are_derived_on_every_request(self):
        first = self._get("tool", True, False).get_json()
        self.assertEqual(first["status"], "steps-remain")
        pipeline = self.repos / "tool-pipeline"
        pipeline.mkdir()
        (pipeline / "task-domains.json").write_text("{}", encoding="utf-8")
        second = self._get("tool", True, True).get_json()
        self.assertEqual(second["status"], "complete")

    def test_pipeline_present_does_not_mark_register_done(self):
        pipeline = self.repos / "tool-pipeline"
        pipeline.mkdir()
        (pipeline / "task-domains.json").write_text("{}", encoding="utf-8")
        j = self._get("tool", True, False).get_json()
        self.assertEqual(j["status"], "steps-remain")
        done = {s["id"]: s["done"] for s in j["steps"]}
        self.assertEqual(done, {"register": False, "pipeline": True})

    def test_no_repo_chosen_has_no_steps(self):
        j = self._get(None, False, False).get_json()
        self.assertEqual(j["status"], "no-repo")

    def test_derive_failure_still_renders_without_steps(self):
        with mock.patch.object(app_mod, "derive_steps", side_effect=RuntimeError("boom")):
            r = self._get("tool", True, False)
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertTrue(j["stepsError"])
        self.assertIsNone(j["steps"])
        self.assertNotEqual(j["status"], "steps-remain")


class RepoStepsPageTests(unittest.TestCase):
    def test_the_gate_is_now_the_derived_status(self):
        self.assertIn("now.status==='steps-remain'", PAGE)
        self.assertNotIn("if(now.name&&!now.exists)", PAGE)

    def test_done_steps_carry_a_done_marker(self):
        self.assertIn("s.done?'done':'todo'", PAGE)
        self.assertIn("(done)", PAGE)

    def test_failure_shows_the_reload_message(self):
        self.assertIn("Steps unavailable, reload", PAGE)

    def test_create_control_is_inside_the_steps_remain_gate(self):
        self.assertRegex(PAGE, r"now\.status==='steps-remain'\)?\{rcSteps=now\.steps;repoCreateBox\(now\.name")
        self.assertIn('id="rcplan" class="primary">Create repo', PAGE)

    def test_step_list_is_one_column_at_375px(self):
        self.assertRegex(PAGE, r"@media \(max-width:\s*375px\)\s*\{\s*\.dsteps\s*\{[^}]*grid-template-columns:\s*1fr")


if __name__ == "__main__":
    unittest.main()
