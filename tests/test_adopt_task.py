"""Adopt an existing task: an unfiled item is linked to a task that already sits in its repo's pipeline (route /checklist/<id>/adopt)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from server import app as appmod
    from server.core import filing, store
except ImportError:
    appmod = None

CHECKLIST = """# Checklist: Thing

- [ ] FF-1 Adopt the filed task <!-- deps: -->
  Body.
- [ ] FF-2 Already filed <!-- task: adhoc-other-1796000000009 filed: 2026-12-01T00:00:00Z deps: -->
- [x] FF-3 Done <!-- manual: true -->
"""


@unittest.skipIf(appmod is None, "flask and markdown are not installed")
class AdoptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.pipeline = self.tmp / "pipeline"
        (self.pipeline / "queue" / "adhoc").mkdir(parents=True)
        (self.pipeline / "queue" / "adhoc" / "adhoc-existing-1796000000001.json").write_text(json.dumps({"id": "adhoc-existing-1796000000001", "title": "T"}))
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipeline), "domainsPath": "/p/a/d.json", "label": "alpha"}]))
        saved = os.environ.get("FEATUREFORGE_PROJECTS")
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        self.addCleanup(lambda: os.environ.pop("FEATUREFORGE_PROJECTS", None) if saved is None else os.environ.__setitem__("FEATUREFORGE_PROJECTS", saved))
        self.client = appmod.create_app(self.root).test_client()
        self.slug = store.create_feature("Thing", "x\nrepo: alpha", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)

    def adopt(self, item, task):
        return self.client.post(f"/api/features/{self.slug}/checklist/{item}/adopt", json={"task": task})

    def test_a_known_task_is_adopted_the_item_becomes_filed_and_no_task_record_is_written(self):
        before = sorted(p.name for p in self.pipeline.rglob("*.json"))
        r = self.adopt("FF-1", "adhoc-existing-1796000000001")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["task"], "adhoc-existing-1796000000001")
        rows = {x["id"]: x for x in self.client.get(f"/api/features/{self.slug}/checklist").get_json()}
        self.assertTrue(rows["FF-1"]["locked"])
        self.assertEqual(rows["FF-1"]["meta"]["task"], "adhoc-existing-1796000000001")
        self.assertEqual(sorted(p.name for p in self.pipeline.rglob("*.json")), before)

    def test_an_unknown_task_id_is_a_404_with_a_message_and_the_item_stays_unfiled(self):
        r = self.adopt("FF-1", "adhoc-nothing-1")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no such task adhoc-nothing-1", r.get_json()["error"])
        self.assertNotIn("task:", store.read_file(self.slug, "checklist.md", self.root).split("FF-2")[0])

    def test_an_already_filed_or_done_item_is_a_409(self):
        self.assertEqual(self.adopt("FF-2", "adhoc-existing-1796000000001").status_code, 409)
        self.assertEqual(self.adopt("FF-3", "adhoc-existing-1796000000001").status_code, 409)

    def test_a_missing_task_field_is_a_400(self):
        r = self.client.post(f"/api/features/{self.slug}/checklist/FF-1/adopt", json={})
        self.assertEqual(r.status_code, 400)

    def test_the_page_has_the_adopt_control_and_its_form(self):
        html = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-adopt="', html)
        self.assertIn("/adopt`", html)
        self.assertIn("function adoptForm(", html)


if __name__ == "__main__":
    unittest.main()
