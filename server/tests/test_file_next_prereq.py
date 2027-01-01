import unittest
from unittest import mock

from server.core import checklist, file_next, filing, grill, manager_ledger, store


def _item(iid, title, filed=False, ticked=False):
    return {'id': iid, 'title': title, 'body': [], 'ticked': ticked,
            'meta': {'task': 'task-' + iid} if filed else {}}


class PrereqSelectionTests(unittest.TestCase):
    def setUp(self):
        self.items = []
        self.ledger = []
        patches = [
            mock.patch.object(checklist, 'parse', return_value=[]),
            mock.patch.object(checklist, 'items', side_effect=lambda entries: self.items),
            mock.patch.object(checklist, 'pieces', return_value=[]),
            mock.patch.object(checklist, 'is_held', return_value=False),
            mock.patch.object(checklist, 'is_locked', return_value=False),
            mock.patch.object(checklist, 'milestone', return_value=None),
            mock.patch.object(store, 'read_file', return_value=''),
            mock.patch.object(grill, 'target_repo', return_value={'name': 'repo'}),
            mock.patch.object(filing, 'open_foreign_prereqs', return_value=[]),
            mock.patch.object(file_next, '_build_check', return_value=(None, None)),
            mock.patch.object(manager_ledger, 'append',
                              side_effect=lambda slug, row, root=None: self.ledger.append(row)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def select(self):
        return file_next.next_unit('feat', None)

    def events(self, name):
        return [r for r in self.ledger if r.get('event') == name]

    def test_dependent_waits_for_named_prerequisite(self):
        self.items = [_item('FF-1', 'FF-1 builds the dashboard; needs FF-2.'),
                      _item('FF-2', 'FF-2 writes the schema.')]
        unit = self.select()
        self.assertEqual(unit['key'], 'FF-2')

    def test_dependent_selected_after_prerequisite_is_filed(self):
        self.items = [_item('FF-1', 'FF-1 builds the dashboard; needs FF-2.'),
                      _item('FF-2', 'FF-2 writes the schema.', filed=True),
                      _item('FF-3', 'FF-3 is unrelated.')]
        unit = self.select()
        self.assertEqual(unit['key'], 'FF-1')

    def test_unknown_prerequisite_is_ignored_with_warning(self):
        self.items = [_item('FF-1', 'FF-1 needs FF-9.')]
        with self.assertLogs('server.core.file_next', level='WARNING') as cm:
            unit = self.select()
        self.assertEqual(unit['key'], 'FF-1')
        self.assertIn('FF-9', cm.output[0])
        self.assertEqual(len(self.events('prereq_ignored')), 1)

    def test_two_item_cycle_finishes_and_records_skip_reason(self):
        self.items = [_item('FF-1', 'FF-1 needs FF-2.'), _item('FF-2', 'FF-2 needs FF-1.')]
        unit = self.select()
        self.assertIsNone(unit)
        skipped = self.events('skipped')
        self.assertEqual({r['item'] for r in skipped}, {'FF-1', 'FF-2'})
        self.assertTrue(all(r['reason'] == 'prereq cycle' for r in skipped))

    def test_multi_cycle_skips_only_members_and_unrelated_item_stays_selectable(self):
        self.items = [_item('FF-1', 'FF-1 needs FF-2.'),
                      _item('FF-2', 'FF-2 needs FF-3.'),
                      _item('FF-3', 'FF-3 needs FF-1.'),
                      _item('FF-4', 'FF-4 needs FF-5.'),
                      _item('FF-5', 'FF-5 needs FF-4.'),
                      _item('FF-6', 'FF-6 needs FF-1.'),
                      _item('FF-7', 'FF-7 is unrelated.')]
        unit = self.select()
        self.assertEqual(unit['key'], 'FF-7')
        self.assertEqual({r['item'] for r in self.events('skipped')},
                         {'FF-1', 'FF-2', 'FF-3', 'FF-4', 'FF-5'})

    def test_self_reference_adds_nothing(self):
        self.items = [_item('FF-1', 'FF-1 needs FF-1.')]
        unit = self.select()
        self.assertEqual(unit['key'], 'FF-1')
        self.assertEqual(self.events('skipped'), [])
        self.assertEqual(self.events('prereq_ignored'), [])

    def test_detector_returns_named_numbers_excluding_self(self):
        self.assertEqual(file_next.detect_text_prereqs('FF-1 after FF-2. FF-1 and FF-3 are unrelated.'), {2})
        self.assertEqual(file_next.detect_text_prereqs('FF-1 needs FF-1'), set())


if __name__ == '__main__':
    unittest.main()
