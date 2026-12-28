'''Adopt-or-build decisions: record_decision writes a system case, held keys leave open_questions, and the decision module decides, holds, skips and stars, with no network.'''
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import adopt_cases, adopt_decide, courtesy_star  # noqa: E402

URL = 'https://example.com/foo'
URL_B = 'https://example.com/bar'
URL_G = 'https://example.com/gpl'
URL_W = 'https://example.com/weird'
URL_O = 'https://example.com/owned'
NEW_URL = 'https://example.org/foo'
PRIOR_ART = '''searched: 2026-12-01 status: done
rows:
- Foo https://example.com/foo | label: use | license: MIT | stars: 10 | last commit: 2026-01-01 | reason: close match
'''


def contract_row(name, url, label='use', lic='MIT'):
    return f'- {name} {url} | label: {label} | license: {lic} | stars: 10 | last commit: unknown | reason: close match'


class RecordDecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fdir = Path(tmp.name) / 'feature-x'
        self.fdir.mkdir()
        (self.fdir / 'prior-art.md').write_text(PRIOR_ART, encoding='utf-8')

    def cases_lines(self):
        p = self.fdir / adopt_cases.CASES
        if not p.is_file():
            return []
        return [l for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

    def test_record_decision_appends_one_system_case_with_empty_owner_reason(self):
        case, created = adopt_cases.record_decision(self.fdir, URL, 'adopt', 'license ok')
        self.assertTrue(created)
        lines = self.cases_lines()
        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(row['decidedBy'], 'system')
        self.assertEqual(row['ownerReason'], '')
        self.assertEqual(row['answer'], 'adopt')
        self.assertEqual(row['url'], URL)
        self.assertEqual(case, row)

    def test_second_call_with_same_key_returns_existing_and_writes_nothing(self):
        first, created1 = adopt_cases.record_decision(self.fdir, URL, 'adopt', 'license ok')
        second, created2 = adopt_cases.record_decision(self.fdir, URL, 'build', 'other')
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(second, first)
        self.assertEqual(len(self.cases_lines()), 1)

    def test_rejects_an_answer_outside_the_allowed_set(self):
        with self.assertRaises(adopt_cases.AdoptAnswerError):
            adopt_cases.record_decision(self.fdir, URL, 'maybe', 'x')
        self.assertEqual(self.cases_lines(), [])


class HeldExclusionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fdir = Path(tmp.name) / 'feature-y'
        self.fdir.mkdir()
        (self.fdir / 'prior-art.md').write_text(PRIOR_ART, encoding='utf-8')

    def test_a_held_key_is_absent_from_open_questions(self):
        self.assertEqual(len(adopt_cases.open_questions(self.fdir)), 1)
        (self.fdir / adopt_cases.HELD).write_text(
            json.dumps({'key': URL}) + '\n\nnot json\n', encoding='utf-8')
        self.assertEqual(adopt_cases.open_questions(self.fdir), [])

    def test_without_a_held_file_open_questions_is_unchanged(self):
        self.assertFalse((self.fdir / adopt_cases.HELD).exists())
        questions = adopt_cases.open_questions(self.fdir)
        self.assertEqual(questions, ['Adopt or build `Foo`?'])


class DecideTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.star_calls = []
        self.star_error = None

        def fake_star(feature_dir, case, runner):
            self.star_calls.append(case)
            if self.star_error is not None:
                raise self.star_error
            return {'starredAt': '2026-12-24T00:00:00+00:00'}

        patcher = mock.patch.object(courtesy_star, 'courtesy_star', fake_star)
        patcher.start()
        self.addCleanup(patcher.stop)

    def feature(self, name, body_rows):
        d = self.root / name
        d.mkdir()
        text = '\n'.join(['searched: 2026-12-01 status: done', 'rows:', *body_rows]) + '\n'
        (d / 'prior-art.md').write_text(text, encoding='utf-8')
        return d

    def jsonl(self, d, name):
        p = d / name
        if not p.is_file():
            return []
        return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

    def seed(self, d, name, rows):
        (d / name).write_text(''.join(json.dumps(r, sort_keys=True) + '\n' for r in rows), encoding='utf-8')

    def snapshot(self, d):
        return {f: ((d / f).read_bytes() if (d / f).is_file() else None)
                for f in (adopt_cases.CASES, adopt_cases.HELD, adopt_decide.LOG)}

    def test_permissive_use_adopted_starred_once_adapt_adopted_no_star(self):
        d = self.feature('perm', [contract_row('Foo', URL), contract_row('Bar', URL_B, label='adapt')])
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['decided'], 2)
        self.assertEqual(counts['starred'], 1)
        self.assertEqual([c['url'] for c in self.star_calls], [URL])
        cases = {c['url']: c for c in self.jsonl(d, adopt_cases.CASES)}
        self.assertEqual(cases[URL]['answer'], 'adopt')
        self.assertEqual(cases[URL_B]['answer'], 'adopt')
        self.assertIn('take the parts that fit', cases[URL_B]['decisionReason'])
        self.assertTrue(all(c['decidedBy'] == 'system' for c in cases.values()))
        again = adopt_decide.decide_feature(d)
        self.assertEqual(again['decided'], 0)
        self.assertEqual(len(self.star_calls), 1)

    def test_capital_use_mit_adopted_and_starred_once(self):
        row = {'label': 'Use', 'name': 'Foo', 'url': URL, 'license': 'MIT'}
        self.assertEqual(adopt_decide.classify(row)[0], 'adopt')
        d = self.feature('cap', [])
        case = {'answer': 'adopt', 'label': 'use', 'url': URL, 'name': 'Foo', 'slug': 'cap', 'license': 'MIT'}
        adopt_decide.star_adopted(d, row, case)
        self.assertEqual(len(self.star_calls), 1)

    def test_adapt_only_feature_is_adopted_in_part_with_no_star(self):
        d = self.feature('adapt', [contract_row('Bar', URL_B, label='adapt')])
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['decided'], 1)
        self.assertEqual(counts['starred'], 0)
        self.assertEqual(self.star_calls, [])
        self.assertEqual(self.jsonl(d, adopt_cases.CASES)[0]['answer'], 'adopt')

    def test_protected_new_url_same_name_decided(self):
        d = self.feature('prot', [contract_row('Foo', NEW_URL)])
        self.seed(d, adopt_cases.CASES, [
            {'slug': 'prot', 'name': 'Foo', 'url': '', 'answer': 'build', 'ownerReason': 'mine'}])
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['decided'], 1)
        self.assertEqual(counts['skipped'], 0)
        self.assertIn(NEW_URL, adopt_cases.answered_keys(d))

    def test_unrecognised_licence_held(self):
        d = self.feature('held', [contract_row('Foo', URL, lic='WTFPL-ish')])
        self.assertEqual(len(adopt_cases.open_questions(d)), 1)
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['held'], 1)
        self.assertEqual(counts['decided'], 0)
        self.assertEqual([h['key'] for h in self.jsonl(d, adopt_cases.HELD)], [URL])
        self.assertNotIn(URL, [c.get('url') for c in self.jsonl(d, adopt_cases.CASES)])
        self.assertEqual(adopt_cases.open_questions(d), [])
        self.assertIn(('held'), [l['kind'] for l in self.jsonl(d, adopt_decide.LOG)])

    def test_blank_url_duplicate_names_one_decided_one_held(self):
        d = self.feature('dup', ['result use: bar', 'result use: bar'])
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['decided'], 1)
        self.assertEqual(counts['held'], 1)
        self.assertEqual([h['key'] for h in self.jsonl(d, adopt_cases.HELD)], ['bar'])

    def test_gpl_and_blank_licence_build(self):
        for lic in ('GPL-3.0', 'gplv3', ''):
            with self.subTest(lic=lic):
                route, _ = adopt_decide.classify({'label': 'use', 'name': 'Foo', 'url': URL, 'license': lic})
                self.assertEqual(route, 'build')

    def test_already_answered_logged_left_alone(self):
        d = self.feature('ans', [contract_row('Foo', URL)])
        self.seed(d, adopt_cases.CASES, [
            {'slug': 'ans', 'name': 'Foo', 'url': URL, 'answer': 'build', 'ownerReason': 'mine'}])
        before = (d / adopt_cases.CASES).read_bytes()
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['skipped'], 1)
        self.assertEqual(counts['decided'], 0)
        self.assertEqual((d / adopt_cases.CASES).read_bytes(), before)
        self.assertIn((URL, 'skipped'), [(l['key'], l['kind']) for l in self.jsonl(d, adopt_decide.LOG)])
        self.assertEqual(self.star_calls, [])

    def test_star_exception_keeps_decision_and_logs_star_failed(self):
        self.star_error = RuntimeError('gh blew up')
        d = self.feature('sf', [contract_row('Foo', URL)])
        counts = adopt_decide.decide_feature(d)
        self.assertEqual(counts['decided'], 1)
        self.assertEqual(counts['star_failed'], 1)
        self.assertEqual(counts['starred'], 0)
        cases = self.jsonl(d, adopt_cases.CASES)
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]['answer'], 'adopt')
        self.assertEqual(cases[0]['decidedBy'], 'system')
        self.assertNotIn('starredAt', cases[0])
        self.assertIn(('star-failed', 'gh blew up'),
                      [(l['kind'], l['reason']) for l in self.jsonl(d, adopt_decide.LOG)])

    def test_backfill_failing_feature_continues(self):
        a = self.feature('a', [contract_row('Foo', URL)])
        b = self.feature('b', [])
        (b / 'prior-art.md').write_text('not a prior-art file\n', encoding='utf-8')
        c = self.feature('c', [contract_row('Bar', URL_B)])
        with contextlib.redirect_stderr(io.StringIO()) as err:
            summary = adopt_decide.run_backfill([a, b, c])
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['features']['a']['decided'], 1)
        self.assertEqual(summary['features']['c']['decided'], 1)
        self.assertIn('failed', summary['features']['b'])
        self.assertIn('feature', err.getvalue())

    def test_backfill_twice_idempotent(self):
        d = self.feature('idem', [
            contract_row('Foo', URL), contract_row('Bar', URL_B, label='adapt'),
            contract_row('Gpl', URL_G, lic='GPL-3.0'), contract_row('Weird', URL_W, lic='WTFPL-ish'),
            contract_row('Owned', URL_O), 'result use: bar', 'result use: bar'])
        self.seed(d, adopt_cases.CASES, [
            {'slug': 'idem', 'name': 'Owned', 'url': URL_O, 'answer': 'build', 'ownerReason': 'mine'}])
        adopt_decide.run_backfill([d])
        first = self.snapshot(d)
        self.assertTrue(all(v is not None for v in first.values()))
        adopt_decide.run_backfill([d])
        self.assertEqual(self.snapshot(d), first)

    def test_every_skip_hold_starfail_logged(self):
        self.star_error = RuntimeError('gh down')
        d = self.feature('all', [contract_row('Foo', URL), contract_row('Weird', URL_W, lic='WTFPL-ish'),
                                 contract_row('Owned', URL_O)])
        self.seed(d, adopt_cases.CASES, [
            {'slug': 'all', 'name': 'Owned', 'url': URL_O, 'answer': 'build', 'ownerReason': 'mine'}])
        adopt_decide.decide_feature(d)
        logged = {(l['key'], l['kind']) for l in self.jsonl(d, adopt_decide.LOG)}
        self.assertIn((URL, 'star-failed'), logged)
        self.assertIn((URL_W, 'held'), logged)
        self.assertIn((URL_O, 'skipped'), logged)
        self.assertEqual({h['key'] for h in self.jsonl(d, adopt_cases.HELD)}, {URL_W})
        new_cases = [c for c in self.jsonl(d, adopt_cases.CASES) if c['url'] != URL_O]
        self.assertTrue(new_cases)
        self.assertTrue(all(c['decidedBy'] == 'system' for c in new_cases))

    def test_classify_order(self):
        route, reason = adopt_decide.classify({'label': 'adapt', 'name': 'Foo', 'url': URL, 'license': ''})
        self.assertEqual(route, 'build')
        self.assertTrue(reason.startswith('no licence stated'))
        self.assertTrue(adopt_decide.classify({'label': 'learn', 'name': 'Foo', 'url': URL, 'license': 'MIT'})[1].startswith('verdict learn'))
        self.assertEqual(adopt_decide.classify({'label': 'adapt', 'name': 'Foo', 'url': URL, 'license': 'GPL-3.0'})[0], 'build')
        self.assertEqual(adopt_decide.classify({'label': 'use', 'name': 'Foo', 'url': URL, 'license': 'MIT'})[0], 'adopt')
        self.assertEqual(adopt_decide.classify({'label': 'use', 'name': 'Foo', 'url': URL, 'license': 'WTFPL-ish'})[0], 'ceo')
        self.assertEqual(adopt_decide.classify({'label': 'use', 'name': '', 'url': ''})[0], 'skip')

    def test_licence_choice_needs_one_permissive_side(self):
        def route(lic):
            return adopt_decide.classify({'label': 'use', 'name': 'Foo', 'url': URL, 'license': lic})[0]
        for lic in ('MIT OR Apache-2.0', 'Apache-2.0 OR MIT', 'MIT/Apache-2.0', 'GPL-3.0 OR MIT'):
            self.assertEqual(route(lic), 'adopt', lic)
        for lic in ('MIT AND GPL-3.0', 'GPL-3.0 OR AGPL-3.0', '(MIT OR Apache-2.0) AND GPL-3.0', 'Apache-2.0 WITH LLVM-exception'):
            self.assertEqual(route(lic), 'ceo', lic)

    def test_cli_backfill_returns_zero_and_prints_summary(self):
        self.feature('cli', [contract_row('Foo', URL)])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = adopt_decide.main(['--backfill', '--root', str(self.root)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue())['features']['cli']['decided'], 1)


if __name__ == '__main__':
    unittest.main()
