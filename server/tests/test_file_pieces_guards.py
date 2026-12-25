'''Guard-path tests for filing._file_pieces: unknown piece id, lint-blocked pieces, and the accept_lint path.

The blocked path runs before any write, so the queue stub fails the test if a write is attempted.
The accept path stubs every collaborator that touches a repo, queue or file.
'''
import unittest

from server.core import filing


def _no_write(*args, **kwargs):
    raise AssertionError("_queue_task must not be called on a guard path")


class FilePiecesGuardTests(unittest.TestCase):
    def setUp(self):
        names = ["_queue_task", "_write_entries", "record_text", "format_pipeline_stamp",
                 "size_warnings", "project_for"]
        saved = {n: getattr(filing, n) for n in names}
        saved_target = filing.grill.target_repo
        for n, v in saved.items():
            self.addCleanup(setattr, filing, n, v)
        self.addCleanup(setattr, filing.grill, "target_repo", saved_target)
        filing._queue_task = _no_write
        filing.grill.target_repo = lambda slug, root=None: {"name": "alpha"}
        filing.project_for = lambda name: {"label": "alpha", "repoRoot": "/r/alpha"}
        filing.size_warnings = lambda slug, pieces, root=None: [[] for _ in pieces]

    def _item(self, body_lines):
        return {"id": "FF-1", "meta": {}, "body": list(body_lines)}

    def test_unknown_piece_id_raises(self):
        it = self._item(["- [ ] 1a Build the core", "  Write core.py with tests."])
        with self.assertRaises(filing.FilingError) as cm:
            filing._file_pieces("thing", [], it, "FF-1", "9z", False, ".", {"label": "alpha", "repoRoot": "/r/alpha"}, [])
        self.assertEqual(str(cm.exception), "no such piece 9z in FF-1")

    def test_lint_flagged_piece_blocked_without_accept(self):
        it = self._item(["- [ ] 1a Watch things", "  Check the folder every 5 minutes."])
        with self.assertRaises(filing.FilingError) as cm:
            filing._file_pieces("thing", [], it, "FF-1", None, False, ".", {"label": "alpha", "repoRoot": "/r/alpha"}, [])
        self.assertIn("1a", str(cm.exception))
        self.assertIsNone(filing.checklist.pieces(it)[0]["meta"].get("task"))

    def test_lint_flagged_piece_filed_with_accept(self):
        filing._queue_task = lambda *a, **k: "T-1"
        filing._write_entries = lambda *a, **k: None
        filing.record_text = lambda *a, **k: "text"
        filing.format_pipeline_stamp = lambda label: "stamp"
        it = self._item(["- [ ] 1a Watch things", "  Check the folder every 5 minutes."])
        out = filing._file_pieces("thing", [], it, "FF-1", None, True, ".", {"label": "alpha", "repoRoot": "/r/alpha"}, [])
        self.assertEqual(out["task"], "T-1")
        self.assertEqual(out["pieces"][0]["piece"], "1a")
        self.assertEqual(out["pieces"][0]["status"], "filed")
        self.assertTrue(any("1a" in w for w in out["warnings"]), out["warnings"])


if __name__ == "__main__":
    unittest.main()
