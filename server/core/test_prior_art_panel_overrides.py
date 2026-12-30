'''Tests for license overrides applied in prior_art_panel.panel (unittest; no network, temp dirs only).'''
import datetime
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server.core import license_overrides as lo
from server.core import prior_art_panel as pap

LOAD = 'server.core.prior_art.load_prior_art'
URL_A = 'https://example.com/a'
URL_B = 'https://example.com/b'


def _loaded():
    parsed = {
        'searched': datetime.date(2026, 1, 1),
        'status': 'done',
        'queries': ['q1'],
        'failures': [],
        'results': [
            {'url': URL_A, 'name': 'A', 'label': 'learn', 'lineno': 3},
            {'url': URL_B, 'name': 'B', 'label': 'use', 'lineno': 9},
        ],
    }
    return {'state': 'done', 'parsed': parsed, 'error': None}


class TestPanelOverrides(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.fdir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _panel(self):
        with mock.patch(LOAD, return_value=_loaded()):
            return pap.panel(self.fdir)

    def _by_url(self, out):
        rows = {}
        for r in out['adopt'] + out['others']:
            rows[r['url']] = r
        return rows

    def test_override_row_sets_label_and_note(self):
        lo.write_override(self.fdir, URL_A, 'allow-use', 'owner says ok')
        rows = self._by_url(self._panel())
        self.assertEqual(rows[URL_A]['label'], 'allow-use')
        self.assertEqual(rows[URL_A]['override_note'], 'license override by owner')

    def test_result_without_row_unchanged(self):
        lo.write_override(self.fdir, URL_A, 'allow-use', 'owner says ok')
        rows = self._by_url(self._panel())
        self.assertEqual(rows[URL_B]['label'], 'use')
        self.assertNotIn('override_note', rows[URL_B])

    def test_no_file_matches_baseline(self):
        out = self._panel()
        rows = self._by_url(out)
        self.assertEqual(rows[URL_B]['label'], 'use')
        self.assertNotIn('override_note', rows[URL_B])
        self.assertNotIn('override_note', rows.get(URL_A, {}))
        self.assertEqual(out['counts']['learn'], 1)
        self.assertEqual(out['counts']['use'], 1)

    def test_corrupt_file_matches_no_file(self):
        baseline = self._panel()
        (self.fdir / 'license-overrides.json').write_text('{not json', encoding='utf-8')
        self.assertEqual(self._panel(), baseline)


    def test_override_keyed_by_url_ignores_same_title(self):
        loaded = _loaded()
        loaded['parsed']['results'] = [
            {'url': URL_A, 'title': 'Same title', 'name': 'A', 'label': 'learn', 'lineno': 3},
            {'url': URL_B, 'title': 'Same title', 'name': 'B', 'label': 'learn', 'lineno': 9},
        ]
        lo.write_override(self.fdir, URL_A, 'allow-use', 'owner ok')
        with mock.patch(LOAD, return_value=loaded):
            rows = self._by_url(pap.panel(self.fdir))
        self.assertEqual(rows[URL_A]['label'], 'allow-use')
        self.assertEqual(rows[URL_B]['label'], 'learn')
        self.assertNotIn('override_note', rows[URL_B])

    def test_counts_and_others_use_overridden_label(self):
        lo.write_override(self.fdir, URL_B, 'learn', 'owner ok')
        with mock.patch(LOAD, return_value=_loaded()):
            out = pap.panel(self.fdir)
        self.assertEqual(out['counts']['use'], 0)
        self.assertEqual(out['counts']['learn'], 2)
        self.assertEqual(out['othersTotal'], 2)
        self.assertIn(URL_B, [r['url'] for r in out['others']])
        self.assertEqual(self._by_url(out)[URL_B]['label'], 'learn')


if __name__ == '__main__':
    unittest.main()
