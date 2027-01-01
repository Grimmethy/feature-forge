'''Import-order and behaviour tests for the checklist <-> checklist_guard pair.

Each import order runs in a fresh interpreter so no module state is shared between the two checks. A module-level
import cycle makes one of these fail with ImportError. The behaviour tests call the guard functions directly with
in-memory block strings, so each TAG_MARKERS value, the tag test, the label parse and the raise are each pinned.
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


class ChecklistGuardBehaviourTests(unittest.TestCase):
    def test_tag_markers_are_the_three_expected_values(self):
        self.assertEqual(checklist_guard.TAG_MARKERS, ('task:', 'filed:', 'merged:'))

    def test_each_tag_marker_makes_a_dropped_block_raise(self):
        for marker in ('task:', 'filed:', 'merged:'):
            with self.subTest(marker=marker):
                before = ['- [x] 3a Build it <!-- %s X -->' % marker]
                with self.assertRaises(ChecklistError) as cm:
                    checklist_guard.assert_tagged_pieces_kept('FF-1', before, [])
                self.assertIn('tagged piece 3a was dropped', str(cm.exception))

    def test_is_tagged_true_for_each_marker(self):
        for marker in ('task:', 'filed:', 'merged:'):
            with self.subTest(marker=marker):
                self.assertTrue(checklist_guard._is_tagged('- [x] 3a Build <!-- %s X -->' % marker))

    def test_is_tagged_false_for_untagged_block(self):
        self.assertFalse(checklist_guard._is_tagged('- [ ] 3a Build it'))

    def test_untagged_piece_dropped_does_not_raise(self):
        before = ['- [ ] 3a Build it']
        checklist_guard.assert_tagged_pieces_kept('FF-1', before, [])

    def test_tagged_piece_unchanged_does_not_raise(self):
        block = '- [x] 3a Build it <!-- task: T-1 -->'
        checklist_guard.assert_tagged_pieces_kept('FF-1', [block], [block])

    def test_tagged_piece_altered_raises(self):
        before = ['- [x] 3a Build it <!-- task: T-1 -->']
        after = ['- [x] 3a Build it changed <!-- task: T-1 -->']
        with self.assertRaises(ChecklistError) as cm:
            checklist_guard.assert_tagged_pieces_kept('FF-1', before, after)
        self.assertIn('tagged piece 3a was altered', str(cm.exception))

    def test_new_blocks_may_be_added(self):
        checklist_guard.assert_tagged_pieces_kept(
            'FF-1', ['- [x] 3a Build <!-- task: T-1 -->'],
            ['- [x] 3a Build <!-- task: T-1 -->', '- [ ] 4a New'])

    def test_label_parses_piece_label_when_grammar_matches(self):
        self.assertEqual(checklist_guard._label('- [ ] 4a Title here'), '4a')

    def test_label_falls_back_to_stripped_first_line_when_no_label(self):
        self.assertEqual(checklist_guard._label('- [ ] Just a title  '), '- [ ] Just a title')


if __name__ == '__main__':
    unittest.main()
