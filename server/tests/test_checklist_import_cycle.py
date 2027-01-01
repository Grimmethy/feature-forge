'''Import-order tests for the checklist <-> checklist_guard pair.

Each order runs in a fresh interpreter so no module state is shared between the two checks. A module-level
import cycle makes one of these fail with ImportError. A third test checks that the guard still raises
ChecklistError after its import was moved into the function body.
'''
import os
import subprocess
import sys
import unittest

from server.core import checklist_guard
from server.core.checklist import ChecklistError

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def _import_in_fresh_interpreter(first, second):
    code = 'import %s\nimport %s\n' % (first, second)
    return subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True)


class ChecklistImportCycleTests(unittest.TestCase):
    def test_guard_first_then_checklist(self):
        r = _import_in_fresh_interpreter('server.core.checklist_guard', 'server.core.checklist')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_checklist_first_then_guard(self):
        r = _import_in_fresh_interpreter('server.core.checklist', 'server.core.checklist_guard')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_guard_still_raises_checklist_error_when_tagged_piece_dropped(self):
        before = ['- [x] 3a Build it <!-- task: T-1 -->']
        with self.assertRaises(ChecklistError) as cm:
            checklist_guard.assert_tagged_pieces_kept('FF-1', before, [])
        self.assertIn('tagged piece 3a was dropped', str(cm.exception))


if __name__ == '__main__':
    unittest.main()
