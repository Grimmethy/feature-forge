"""Saving the raw checklist editor must not drop a task stamp the server wrote (friction 2714)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.app import create_app
from server.core import checklist_guard, store

STAMPED = "# Checklist: Alpha\n\n- [ ] FF-1 First <!-- task: adhoc-ff-1-111 -->\n  body one\n- [ ] FF-2 Second\n  - [ ] 2a Piece <!-- task: adhoc-ff-2a-222 -->\n"
STALE = "# Checklist: Alpha\n\n- [ ] FF-1 First\n  body one edited\n- [ ] FF-2 Second\n  - [ ] 2a Piece\n"


class SaveKeepsLinksTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = create_app(self.root).test_client()
        self.assertEqual(self.client.post("/api/features", json={"title": "Alpha", "request": "build alpha"}).status_code, 201)
        store.write_file("alpha", "checklist.md", STAMPED, self.root)

    def put(self, text, **extra):
        return self.client.put("/api/features/alpha/file?path=checklist.md", json={"text": text, **extra})

    def test_stale_text_without_the_stamps_is_refused_and_names_the_items(self):
        r = self.put(STALE)
        self.assertEqual(r.status_code, 409)
        self.assertIn("FF-1", r.get_json()["error"])
        self.assertIn("FF-2/2a", r.get_json()["error"])
        self.assertEqual(store.read_file("alpha", "checklist.md", self.root), STAMPED)

    def test_a_different_task_stamp_is_refused_too(self):
        r = self.put(STAMPED.replace("adhoc-ff-1-111", "adhoc-ff-1-999"))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["lost"], ["FF-1"])

    def test_text_that_keeps_the_stamps_saves(self):
        text = STAMPED.replace("body one", "body one edited")
        self.assertEqual(self.put(text).status_code, 200)
        self.assertIn("edited", store.read_file("alpha", "checklist.md", self.root))

    def test_an_explicit_drop_saves(self):
        self.assertEqual(self.put(STALE, dropTaskLinks=True).status_code, 200)

    def test_other_files_are_not_checked(self):
        self.assertEqual(self.client.put("/api/features/alpha/file?path=plan.md", json={"text": "plain"}).status_code, 200)

    def test_lost_task_links_is_empty_for_an_unstamped_old_text(self):
        self.assertEqual(checklist_guard.lost_task_links(STALE, STAMPED), [])


if __name__ == "__main__":
    unittest.main()
