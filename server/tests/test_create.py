"""Tests for the '## Checked for duplicates' section of request.md (POST /api/features, store.create_feature).
Run: .venv/bin/python -m pytest server/tests/test_create.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from server.app import create_app
    from server.core import store
except ImportError:
    create_app = None
    store = None


@unittest.skipIf(create_app is None, 'flask and markdown are not installed')
class CheckedForDuplicatesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = create_app(self.root).test_client()

    def request_md(self, slug):
        return (self.root / slug / 'request.md').read_text(encoding='utf-8')

    def post(self, **extra):
        return self.client.post('/api/features', json={'title': 'Dark mode', 'request': 'Make it dark.', **extra})

    def test_section_is_written_with_slugs_tasks_and_reason(self):
        r = self.post(checked_for_duplicates={'slugs': ['night-theme', 'themes'], 'tasks': ['task-1'], 'reason': 'different repo'})
        self.assertEqual(r.status_code, 201, r.get_json())
        text = self.request_md(r.get_json()['slug'])
        self.assertIn('## Checked for duplicates\n\nChecked for duplicates: night-theme, themes, task-1, created new because: different repo', text)
        self.assertTrue(text.index('Make it dark.') < text.index('## Checked for duplicates'))

    def test_empty_reason_becomes_no_reason_given(self):
        for extra in ({'reason': ''}, {'reason': '   '}, {}):
            self.root_clean()
            r = self.post(checked_for_duplicates={'slugs': ['a-feature'], **extra})
            self.assertIn('Checked for duplicates: a-feature, created new because: no reason given', self.request_md(r.get_json()['slug']))

    def test_no_check_leaves_request_md_unchanged(self):
        r = self.post()
        self.assertEqual(self.request_md(r.get_json()['slug']), '# Dark mode\n\nMake it dark.\n')

    def test_malformed_check_is_refused_and_creates_nothing(self):
        for bad in ('text', {'slugs': 'a'}, {'slugs': [1]}, {'reason': 5}, {'tasks': {'a': 1}}):
            r = self.post(checked_for_duplicates=bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn('checked_for_duplicates', r.get_json()['error'])
            self.assertEqual(list(self.root.iterdir()), [], bad)

    def test_store_function_takes_the_check_directly(self):
        slug = store.create_feature('Dark mode', '', self.root, checked_for_duplicates={'slugs': []})
        self.assertEqual(self.request_md(slug), '# Dark mode\n\n## Checked for duplicates\n\nChecked for duplicates: none, created new because: no reason given\n')

    def test_empty_check_object_still_records_that_a_check_happened(self):
        r = self.post(checked_for_duplicates={})
        self.assertIn('Checked for duplicates: none, created new because: no reason given', self.request_md(r.get_json()['slug']))

    def test_create_returns_slug_immediately(self):
        r = self.post()
        self.assertEqual(r.status_code, 201, r.get_json())
        data = r.get_json()
        self.assertIn('slug', data)
        slug = data['slug']
        self.assertTrue((self.root / slug / 'request.md').is_file())

    def root_clean(self):
        import shutil
        for p in list(self.root.iterdir()):
            shutil.rmtree(p) if p.is_dir() else p.unlink()


if __name__ == '__main__':
    unittest.main()
