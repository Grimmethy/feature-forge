'''Tests for server.core.delivering_ref (unittest; in-memory fakes, plus a temp dir for build_index).'''
import os
import tempfile
import unittest
from pathlib import Path

from server.core import delivering_ref as dr

N = '1234567890123'
MERGED_CHAIN = '1797984941357'


def _rec(task_id, state='pending'):
    m = dr._RECORD_RE.search(task_id)
    return dr.Record(task_id, state, Path('/x') / (task_id + '.json'), m.group(1), m.group(2))


def _index(*recs):
    idx = dr.Index()
    for r in recs:
        idx.records[r.task_id] = r
        idx.by_key.setdefault((r.number, r.step), []).append(r)
    return idx


NO = lambda rec: False
YES = lambda rec: True


class TestResolve(unittest.TestCase):
    def test_two_matches_is_ambiguous_not_resolved(self):
        idx = _index(_rec('adhoc-a-' + N), _rec('adhoc-b-' + N))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, None), idx, YES, YES)
        self.assertEqual(res.outcome, 'ambiguous')
        self.assertTrue(res.reason)
        self.assertNotEqual(res.outcome, 'resolved')
        self.assertIn('adhoc-a-' + N, res.reason)

    def test_no_match_is_none_not_resolved(self):
        idx = _index(_rec('adhoc-a-9999999999999'))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, None), idx, YES, YES)
        self.assertEqual(res.outcome, 'none')
        self.assertTrue(res.reason)
        self.assertNotEqual(res.outcome, 'resolved')

    def test_single_finished_match_resolves(self):
        idx = _index(_rec('adhoc-a-' + N))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, None), idx, YES, NO)
        self.assertEqual(res.outcome, 'resolved')
        self.assertTrue(res.reason)

    def test_single_unfinished_match_does_not_resolve(self):
        idx = _index(_rec('adhoc-a-' + N))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, None), idx, NO, NO)
        self.assertEqual(res.outcome, 'linked_unmerged')
        self.assertNotEqual(res.outcome, 'resolved')
        self.assertTrue(res.reason)

    def test_single_unfinished_merged_match_is_linked_merged(self):
        idx = _index(_rec('adhoc-a-' + N))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, None), idx, NO, YES)
        self.assertEqual(res.outcome, 'linked_merged')
        self.assertNotEqual(res.outcome, 'resolved')

    def test_finished_step_ref_resolves(self):
        # the real case: 'both halves merged by ...1797984941357-5', and that chain step is merged
        idx = _index(_rec('adhoc-a-' + MERGED_CHAIN + '-5'))
        res = dr.resolve_delivering_ref(dr.ShortRef(MERGED_CHAIN, '5'), idx, YES, YES)
        self.assertEqual(res.outcome, 'resolved')
        self.assertTrue(res.reason)

    def test_finished_step_ref_does_not_match_other_steps(self):
        # a finished step 5 must not resolve a ref to step 4 or the bare number of the same task
        idx = _index(_rec('adhoc-a-' + MERGED_CHAIN + '-5'))
        res = dr.resolve_delivering_ref(dr.ShortRef(MERGED_CHAIN, '4'), idx, YES, YES)
        self.assertEqual(res.outcome, 'none')
        res = dr.resolve_delivering_ref(dr.ShortRef(MERGED_CHAIN, None), idx, YES, YES)
        self.assertEqual(res.outcome, 'none')

    def test_unfinished_step_ref_is_chain_step(self):
        idx = _index(_rec('adhoc-a-' + N + '-2'))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, '2'), idx, NO, NO)
        self.assertEqual(res.outcome, 'chain_step')
        self.assertNotEqual(res.outcome, 'resolved')
        self.assertTrue(res.reason)

    def test_step_ref_with_two_matches_is_ambiguous(self):
        idx = _index(_rec('adhoc-a-' + N + '-2'), _rec('adhoc-b-' + N + '-2'))
        res = dr.resolve_delivering_ref(dr.ShortRef(N, '2'), idx, YES, YES)
        self.assertEqual(res.outcome, 'ambiguous')
        self.assertNotEqual(res.outcome, 'resolved')

    def test_unknown_outcome_is_rejected(self):
        with self.assertRaises(ValueError):
            dr.Resolution('bogus', 'x')

    def test_empty_reason_is_rejected(self):
        with self.assertRaises(ValueError):
            dr.Resolution('none', '')


class TestParse(unittest.TestCase):
    def test_plain_and_step_forms(self):
        refs = dr.parse_short_refs('done in %s, then %s-3 and %s.' % (N, N, N))
        self.assertEqual(refs, [dr.ShortRef(N, None), dr.ShortRef(N, '3'), dr.ShortRef(N, None)])

    def test_no_digits_no_refs(self):
        self.assertEqual(dr.parse_short_refs('nothing here 12345'), [])

    def test_longer_number_is_not_a_13_digit_ref(self):
        self.assertEqual(dr.parse_short_refs('x' + N + '4'), [])


class TestBuildIndex(unittest.TestCase):
    def test_lists_each_folder_once_and_drafting_wins(self):
        with tempfile.TemporaryDirectory() as d:
            q = Path(d) / 'queue'
            (q / 'pending').mkdir(parents=True)
            (q / 'drafting' / 'lane1').mkdir(parents=True)
            (q / 'pending' / ('adhoc-a-' + N + '.json')).write_text('{}')
            (q / 'drafting' / 'lane1' / ('adhoc-a-' + N + '.json')).write_text('{}')
            (q / 'pending' / ('adhoc-b-' + N + '-2.json')).write_text('{}')
            (q / 'pending' / 'notes.txt').write_text('x')
            # the same project listed twice (alias path) is read once
            idx = dr.build_index([{'pipelineDir': d}, {'pipelineDir': d}, {}])
            self.assertEqual(idx.records['adhoc-a-' + N].state, 'drafting')
            self.assertEqual(idx.records['adhoc-b-' + N + '-2'].step, '2')
            self.assertEqual(len(idx.lookup(N, None)), 1)
            self.assertEqual(len(idx.lookup(N, '2')), 1)
            self.assertNotIn('notes', idx.records)

    def test_missing_pipeline_dir_gives_empty_index(self):
        idx = dr.build_index([{'pipelineDir': os.path.join(tempfile.gettempdir(), 'no-such-pipeline-dir-xyz')}])
        self.assertEqual(idx.records, {})


if __name__ == '__main__':
    unittest.main()
