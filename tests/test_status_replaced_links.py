'''Tests for the short references that replaced_links and _replacement read in server/core/status.py: a bare 13-digit number in the
archive reason, a 'linked: replaced-by' history line on a pending-merge record, and a chain step id. Each test has its own temp pipeline.'''
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import delivering_ref, status

OWN = 'adhoc-own-archived-1796000000001'
FIN = 'adhoc-carry-one-1796000000101'
PEND = 'adhoc-carry-two-1796000000102'
DUP_A = 'adhoc-dup-alpha-1796000000301'
DUP_B = 'adhoc-dup-beta-1796000000301'
HUB9 = 'adhoc-hub-nine-1796170079970'
HUB87 = 'adhoc-hub-eighty-seven-1795994533234'
PARENT = 'adhoc-chain-step-1797984941357'
STEP = 'adhoc-chain-step-1797984941357-5'
MERGED = {'status': 'done', 'mergedAt': '2026-12-01T02:00:00+00:00'}


def archived(reason):
    return {'status': 'done', 'terminalDisposition': 'abandoned',
            'manualArchive': {'at': '2026-12-01T05:00:00+00:00', 'from': 'blocked', 'reason': reason}}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pipe = Path(tmp.name) / 'pipe'
        for state in ('done', 'pending'):
            (self.pipe / 'queue' / state).mkdir(parents=True)
        self.projects = [{'repoRoot': '/r/alpha', 'pipelineDir': str(self.pipe), 'domainsPath': 'x', 'label': 'alpha'}]

    def put(self, state, tid, rec):
        (self.pipe / 'queue' / state / (tid + '.json')).write_text(json.dumps(rec))

    def index(self):
        return delivering_ref.build_index(self.projects)

    def links(self, rec):
        return status.replaced_links(rec, OWN, self.index(), self.projects, 'alpha')

    def replacing(self, rec):
        return status._replacement(rec, OWN, self.projects, 'alpha', (), None, self.index())


class ShortReferenceTests(Base):
    def test_cause_1_a_short_number_naming_one_finished_task_ticks(self):
        self.put('done', FIN, dict(MERGED, id=FIN))
        r = self.replacing(archived('replaced by 1796000000101, merged'))
        self.assertEqual(r['done'], [FIN])
        self.assertEqual(r['open'], [])
        self.assertIsNotNone(r['stamp'])

    def test_cause_2_a_chain_step_keeps_its_step_and_the_parent_does_not_count(self):
        self.put('done', PARENT, dict(MERGED, id=PARENT))
        self.put('pending', STEP, {'status': 'pending'})
        self.assertEqual(status.TASK_ID_RE.findall('replaced by ' + STEP), [STEP])
        r = self.replacing(archived('replaced by ' + STEP))
        self.assertEqual(r['open'], [STEP])
        self.assertEqual(r['done'], [])
        self.assertIsNone(r['stamp'])

    def test_cause_3_a_linked_line_on_a_pending_merge_record_gives_its_task(self):
        self.put('done', FIN, dict(MERGED, id=FIN))
        rec = {'terminalDisposition': 'pending-merge', 'history': [{'stage': 'done', 'detail': 'linked: replaced-by 1796000000101'}]}
        self.assertEqual(self.links(rec), ([FIN], []))
        self.assertEqual(self.replacing(rec)['done'], [FIN])

    def test_an_unmerged_link_ticks_nothing_and_the_hub_numbers_stay_open(self):
        self.put('pending', HUB9, {'status': 'pending'})
        self.put('pending', HUB87, {'status': 'pending'})
        for number in ('1796170079970', '1795994533234'):
            rec = {'terminalDisposition': 'pending-merge', 'history': [{'detail': 'linked: replaced-by ' + number}]}
            self.assertEqual(self.links(rec), ([], [(number, 'linked to unmerged task')]))
            r = self.replacing(rec)
            self.assertIsNone(r['stamp'])
            self.assertEqual(r['done'], [])

    def test_a_linked_line_on_a_record_that_is_not_pending_merge_is_ignored(self):
        self.put('done', FIN, dict(MERGED, id=FIN))
        rec = {'terminalDisposition': 'abandoned', 'history': [{'stage': 'done', 'detail': 'linked: replaced-by 1796000000101'}]}
        self.assertEqual(self.links(rec), ([], []))
        r = self.replacing(rec)
        self.assertTrue(r is None or (r['done'] == [] and r['stamp'] is None))

    def test_cause_4_two_records_with_the_same_number_do_not_tick(self):
        self.put('done', DUP_A, dict(MERGED, id=DUP_A))
        self.put('done', DUP_B, dict(MERGED, id=DUP_B))
        rec = archived('replaced by 1796000000301')
        self.assertIn(('1796000000301', 'matches 2 records'), self.links(rec)[1])
        r = self.replacing(rec)
        self.assertIsNone(r['stamp'])
        self.assertEqual(r['done'], [])

    def test_cause_5_one_finished_and_one_ambiguous_reference_do_not_tick(self):
        self.put('done', FIN, dict(MERGED, id=FIN))
        self.put('done', DUP_A, dict(MERGED, id=DUP_A))
        self.put('done', DUP_B, dict(MERGED, id=DUP_B))
        r = self.replacing(archived('replaced by ' + FIN + ' and 1796000000301'))
        self.assertEqual(r['done'], [FIN])
        self.assertIn('1796000000301', r['open'])
        self.assertIsNone(r['stamp'])

    def test_a_number_that_matches_nothing_is_listed_and_does_not_tick(self):
        rec = archived('replaced by 1796000000999')
        self.assertEqual(self.links(rec), ([], [('1796000000999', 'matches no task')]))
        self.assertIsNone(self.replacing(rec))

    def test_a_reference_to_an_unfinished_task_does_not_tick(self):
        self.put('pending', PEND, {'status': 'pending'})
        r = self.replacing(archived('replaced by 1796000000102'))
        self.assertIsNone(r['stamp'])
        self.assertEqual(r['done'], [])
        self.assertEqual(r['open'], [PEND])

    def test_without_the_index_the_results_are_as_today(self):
        self.put('done', FIN, dict(MERGED, id=FIN))
        rec = archived('replaced by ' + FIN + ' and 1796000000101')
        ids, unclear = status.replaced_links(rec, OWN)
        self.assertEqual(ids, status.replaced_ids(rec, OWN))
        self.assertEqual(unclear, [])
        r = status._replacement(rec, OWN, self.projects, 'alpha')
        self.assertEqual(r['done'], [FIN])
        self.assertNotIn('unclear', r)


if __name__ == '__main__':
    unittest.main()
