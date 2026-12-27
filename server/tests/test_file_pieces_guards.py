'''Guard-path tests for filing._file_pieces.

Each refusal (no such piece, already filed, already done, file X first, no unfiled pieces, an unmet
'after' dependency) is asserted on its exact error text and on the fact that nothing is queued.
The accept path and the met-dependency path stub every collaborator that touches a repo, queue or file.
'''
import unittest

from server.core import filing

PROJECT = {"label": "alpha", "repoRoot": "/r/alpha"}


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

    def _file(self, it, piece_id=None, accept=False, dep_tasks=()):
        return filing._file_pieces("thing", [], it, "FF-1", piece_id, accept, ".", PROJECT, list(dep_tasks))

    def _assert_refused(self, it, message, piece_id=None):
        with self.assertRaises(filing.FilingError) as cm:
            self._file(it, piece_id)
        self.assertEqual(str(cm.exception), message)

    def _recorder(self):
        calls = []

        def queue(*args, **kwargs):
            calls.append((args, kwargs))
            return "T-new"

        filing._queue_task = queue
        filing._write_entries = lambda *a, **k: None
        filing.record_text = lambda *a, **k: "text"
        filing.format_pipeline_stamp = lambda label: "stamp"
        return calls

    def test_unknown_piece_id_raises(self):
        it = self._item(["- [ ] 1a Build the core", "  Write core.py with tests."])
        with self.assertRaises(filing.FilingError) as cm:
            filing._file_pieces("thing", [], it, "FF-1", "9z", False, ".", PROJECT, [])
        self.assertEqual(str(cm.exception), "no such piece 9z in FF-1")

    def test_already_filed_piece_raises_and_queues_nothing(self):
        it = self._item(["- [ ] 1a Build the core <!-- task: T-9 -->", "  Write core.py with tests."])
        self._assert_refused(it, "1a is already filed as T-9", piece_id="1a")

    def test_already_done_piece_raises_and_queues_nothing(self):
        it = self._item(["- [x] 1a Build the core", "  Write core.py with tests."])
        self._assert_refused(it, "1a is already done", piece_id="1a")

    def test_earlier_unfiled_piece_blocks_later_piece(self):
        it = self._item(["- [ ] 1a Build the core", "  Write core.py.",
                         "- [ ] 1b Build the tests", "  Write tests."])
        self._assert_refused(it, "file 1a first: 1b comes after it", piece_id="1b")

    def test_no_unfiled_pieces_raises_and_queues_nothing(self):
        it = self._item(["- [x] 1a Build the core", "  Write core.py."])
        self._assert_refused(it, "FF-1 has no unfiled pieces")

    def test_unmet_after_dependency_on_first_piece_refuses_and_queues_nothing(self):
        it = self._item(["- [ ] 1a Build the core <!-- after: 1b -->", "  Write core.py.",
                         "- [ ] 1b Build the tests", "  Write tests."])
        self._assert_refused(it, "piece 1b in FF-1/1a has no task yet: file it first")

    def test_met_after_dependency_on_first_piece_files_it_waiting_on_peer_task(self):
        calls = self._recorder()
        it = self._item(["- [ ] 1a Build the core <!-- after: 1b -->", "  Write core.py.",
                         "- [ ] 1b Build the tests <!-- task: T-7 -->", "  Write tests."])
        out = self._file(it)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0][4], ["T-7"])
        self.assertEqual(out["pieces"][0]["piece"], "1a")
        self.assertEqual(out["pieces"][0]["status"], "filed")

    def test_lint_flagged_piece_blocked_without_accept(self):
        it = self._item(["- [ ] 1a Watch things", "  Check the folder every 5 minutes."])
        with self.assertRaises(filing.FilingError) as cm:
            filing._file_pieces("thing", [], it, "FF-1", None, False, ".", PROJECT, [])
        self.assertIn("1a", str(cm.exception))
        self.assertIsNone(filing.checklist.pieces(it)[0]["meta"].get("task"))

    def test_lint_flagged_piece_filed_with_accept(self):
        filing._queue_task = lambda *a, **k: "T-1"
        filing._write_entries = lambda *a, **k: None
        filing.record_text = lambda *a, **k: "text"
        filing.format_pipeline_stamp = lambda label: "stamp"
        it = self._item(["- [ ] 1a Watch things", "  Check the folder every 5 minutes."])
        out = filing._file_pieces("thing", [], it, "FF-1", None, True, ".", PROJECT, [])
        self.assertEqual(out["task"], "T-1")
        self.assertEqual(out["pieces"][0]["piece"], "1a")
        self.assertEqual(out["pieces"][0]["status"], "filed")
        self.assertTrue(any("1a" in w for w in out["warnings"]), out["warnings"])


if __name__ == "__main__":
    unittest.main()
