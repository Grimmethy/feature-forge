'''FF-7 adopt picks: refusals, three picks per item, none records, broken and unreadable lines, candidate exclusions, and the command line. Every test uses a temporary feature folder.'''
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import adopt_picks  # noqa: E402

URL_A = 'https://github.com/a/alpha'
URL_B = 'https://github.com/b/beta'
URL_C = 'https://github.com/c/gamma'
URL_D = 'https://github.com/d/delta'


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.fdir = Path(self._tmp.name) / 'feat'
        self.fdir.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def add_case(self, name, url, answer='adopt', license='MIT', reason='close match', stars=10):
        case = {'slug': 'feat', 'name': name, 'url': url, 'label': 'use', 'license': license,
                'stars': stars, 'last_commit': '2026-01-01', 'reason': reason,
                'answer': answer, 'ownerReason': '', 'answeredAt': '2026-12-01T00:00:00+00:00'}
        with open(self.fdir / 'adopt-cases.jsonl', 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(case, sort_keys=True) + '\n')

    def pick_fields(self, url=URL_A, **over):
        fields = {'url': url, 'take': 'use the parser', 'files': ['src/parse.py', 'src/lex.py'], 'why': 'fits'}
        fields.update(over)
        return fields


class RecordPickRefusalTests(FeatureTests):
    def test_refuses_empty_take(self):
        self.add_case('alpha', URL_A)
        with self.assertRaisesRegex(adopt_picks.PickError, 'take'):
            adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(take='  '), 'tester')

    def test_refuses_empty_files(self):
        self.add_case('alpha', URL_A)
        with self.assertRaisesRegex(adopt_picks.PickError, 'files'):
            adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(files=[]), 'tester')

    def test_refuses_project_not_adopted_in_this_feature(self):
        self.add_case('alpha', URL_A, answer='build')
        with self.assertRaisesRegex(adopt_picks.PickError, 'not an adopted result'):
            adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(), 'tester')

    def test_three_picks_accepted_and_fourth_refused(self):
        for name, url in (('alpha', URL_A), ('beta', URL_B), ('gamma', URL_C), ('delta', URL_D)):
            self.add_case(name, url)
        for url in (URL_A, URL_B, URL_C):
            adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(url=url), 'tester')
        with self.assertRaisesRegex(adopt_picks.PickError, 'at most 3'):
            adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(url=URL_D), 'tester')
        picks, report = adopt_picks.picks_for(self.fdir, 'FF-7')
        self.assertEqual(len(picks), 3)
        self.assertIsNone(report['error'])

    def test_the_limit_is_per_item(self):
        self.add_case('alpha', URL_A)
        adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(), 'tester')
        adopt_picks.record_pick(self.fdir, 'FF-8', self.pick_fields(), 'tester')
        picks, _ = adopt_picks.picks_for(self.fdir, 'FF-8')
        self.assertEqual(len(picks), 1)


class NoneAndReadTests(FeatureTests):
    def test_none_is_written_and_read_back(self):
        adopt_picks.record_none(self.fdir, 'FF-9', 'nothing fits: all are GPL')
        rows, report = adopt_picks.picks_for(self.fdir, 'FF-9')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'none')
        self.assertEqual(rows[0]['reason'], 'nothing fits: all are GPL')
        self.assertEqual(report['skipped'], 0)

    def test_none_needs_a_reason(self):
        with self.assertRaisesRegex(adopt_picks.PickError, 'reason'):
            adopt_picks.record_none(self.fdir, 'FF-9', '  ')

    def test_broken_line_is_skipped_and_others_returned(self):
        self.add_case('alpha', URL_A)
        adopt_picks.record_pick(self.fdir, 'FF-7', self.pick_fields(), 'tester')
        with open(self.fdir / adopt_picks.PICKS, 'a', encoding='utf-8') as fh:
            fh.write('{not json\n')
        picks, report = adopt_picks.picks_for(self.fdir, 'FF-7')
        self.assertEqual(len(picks), 1)
        self.assertEqual(report['skipped'], 1)

    def test_unreadable_file_is_reported_not_raised(self):
        (self.fdir / adopt_picks.PICKS).mkdir()
        picks, report = adopt_picks.picks_for(self.fdir, 'FF-7')
        self.assertEqual(picks, [])
        self.assertIsNotNone(report['error'])


class CandidateTests(FeatureTests):
    def test_own_repo_double_and_fork_are_left_out_with_reason(self):
        self.add_case('myrepo', 'https://github.com/x/myrepo')
        self.add_case('alpha', URL_A)
        self.add_case('alpha again', 'https://github.com/a/alpha/')
        self.add_case('alpha-fork', 'https://github.com/c/alpha', reason='fork of a/alpha, close match')
        self.add_case('small', URL_D, stars=1)
        by_name = {c['name']: c for c in adopt_picks.candidates(self.fdir, own_repos={'myrepo'})}
        self.assertTrue(by_name['myrepo']['excluded'])
        self.assertEqual(by_name['myrepo']['reason'], 'one of our own registered repos')
        self.assertFalse(by_name['alpha']['excluded'])
        self.assertTrue(by_name['alpha again']['excluded'])
        self.assertEqual(by_name['alpha again']['reason'], 'same address as an earlier result')
        self.assertTrue(by_name['alpha-fork']['excluded'])
        self.assertIn('fork of', by_name['alpha-fork']['reason'])
        self.assertFalse(by_name['small']['excluded'])
        self.assertIsNone(by_name['small']['reason'])

    def test_only_adopted_results_are_candidates(self):
        self.add_case('alpha', URL_A, answer='build')
        self.assertEqual(adopt_picks.candidates(self.fdir), [])


class CommandLineTests(FeatureTests):
    def run_main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = adopt_picks.main(argv)
        return code, out.getvalue()

    def test_record_none_list_and_candidates_through_main(self):
        self.add_case('alpha', URL_A)
        self.add_case('beta', URL_B)
        feat = str(self.fdir)
        code, _ = self.run_main(['record', feat, '--item', 'FF-7', '--url', URL_A, '--take', 'use the parser',
                                 '--files', 'src/parse.py,src/lex.py', '--by', 'tester'])
        self.assertEqual(code, 0)
        code, _ = self.run_main(['none', feat, '--item', 'FF-8', '--reason', 'nothing fits'])
        self.assertEqual(code, 0)
        code, out = self.run_main(['list', feat, '--item', 'FF-7'])
        self.assertEqual(code, 0)
        self.assertIn('use the parser', out)
        self.assertNotIn('nothing fits', out)
        with mock.patch.object(adopt_picks, '_own_repos', return_value=set()):
            code, out = self.run_main(['candidates', feat])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)), 2)

    def test_refused_record_exits_non_zero_with_reason(self):
        self.add_case('alpha', URL_A)
        feat = str(self.fdir)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, _ = self.run_main(['record', feat, '--item', 'FF-7', '--url', URL_A, '--take', ' ',
                                     '--files', 'a.py', '--by', 'tester'])
        self.assertEqual(code, 1)
        self.assertEqual(adopt_picks.picks_for(self.fdir, 'FF-7')[0], [])


if __name__ == '__main__':
    unittest.main()
