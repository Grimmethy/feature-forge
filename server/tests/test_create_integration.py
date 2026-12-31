"""Integration test for Create with duplicates: the server side of the flow the New feature form runs
(similar list -> in-page question -> Create new anyway -> request.md records the check).
Run: .venv/bin/python -m pytest server/tests/test_create_integration.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from server.app import create_app
except ImportError:
    create_app = None


@unittest.skipIf(create_app is None, 'flask and markdown are not installed')
class CreateWithDuplicatesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = create_app(self.root).test_client()
        r = self.client.post('/api/features', json={'title': 'test-feature', 'request': 'A dark theme for the page.'})
        self.assertEqual(r.status_code, 201, r.get_json())

    def request_md(self, slug):
        return (self.root / slug / 'request.md').read_text(encoding='utf-8')

    def similar(self, title, text):
        r = self.client.get('/api/features/similar', query_string={'title': title, 'text': text})
        self.assertEqual(r.status_code, 200)
        return r.get_json()['features']

    def test_create_with_duplicates_records_check(self):
        title, text = 'Test feature with a night theme', 'A night theme for the page.'
        # (1) typing the title and text shows the existing feature in the similar list
        found = self.similar(title, text)
        self.assertEqual([f['slug'] for f in found], ['test-feature'])
        # (2) the user answers 'Create new anyway' and types no reason: the page sends the slugs it showed
        r = self.client.post('/api/features', json={'title': title, 'request': text,
                                                    'checked_for_duplicates': {'slugs': [f['slug'] for f in found]}})
        self.assertEqual(r.status_code, 201, r.get_json())
        # (3) request.md carries the section with the slug and the default reason, after the user's own text
        body = self.request_md(r.get_json()['slug'])
        self.assertIn('## Checked for duplicates\n\nChecked for duplicates: test-feature, created new because: no reason given', body)
        self.assertTrue(body.index(text) < body.index('## Checked for duplicates'))
        # (4) the existing feature's own request.md is not touched
        self.assertEqual(self.request_md('test-feature'), '# test-feature\n\nA dark theme for the page.\n')

    def test_typed_reason_is_recorded(self):
        found = self.similar('Another test feature page', 'More about the page.')
        r = self.client.post('/api/features', json={'title': 'Another test feature page', 'request': 'More about the page.',
                                                    'checked_for_duplicates': {'slugs': [f['slug'] for f in found], 'reason': 'covers the phone layout'}})
        self.assertIn('created new because: covers the phone layout', self.request_md(r.get_json()['slug']))

    def test_an_exact_title_is_refused_not_offered_as_similar(self):
        self.assertEqual(self.similar('test feature', 'A dark theme for the page.'), [])
        r = self.client.post('/api/features', json={'title': 'test feature', 'request': 'x', 'checked_for_duplicates': {'slugs': ['test-feature']}})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.is_dir()), ['test-feature'])

    def test_create_without_the_question_leaves_request_md_unchanged(self):
        r = self.client.post('/api/features', json={'title': 'Plain one', 'request': 'Nothing similar.'})
        self.assertEqual(self.request_md(r.get_json()['slug']), '# Plain one\n\nNothing similar.\n')


if __name__ == '__main__':
    unittest.main()
