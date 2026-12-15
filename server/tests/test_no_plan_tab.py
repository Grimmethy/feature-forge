"""The plan.md tab is gone (owner decision 2026-12-15, friction row 2365): a new feature gets no plan.md, and the file list
(GET /api/features/<slug>/tree, which draws the tabs) never lists one, also for an older feature whose plan.md is still on disk.
Run: .venv/bin/python -m pytest server/tests/test_no_plan_tab.py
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
class NoPlanTabTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = create_app(self.root).test_client()

    def tree_paths(self, slug):
        r = self.client.get(f'/api/features/{slug}/tree')
        self.assertEqual(r.status_code, 200)
        return [t['path'] for t in r.get_json()]

    def test_new_feature_has_no_plan_file_and_no_plan_tab(self):
        slug = self.client.post('/api/features', json={'title': 'thing', 'request': 'build it'}).get_json()['slug']
        self.assertFalse((self.root / slug / 'plan.md').exists())
        paths = self.tree_paths(slug)
        self.assertNotIn('plan.md', paths)
        self.assertIn('request.md', paths)
        self.assertIn('checklist.md', paths)

    def test_old_plan_file_stays_on_disk_but_has_no_tab(self):
        slug = self.client.post('/api/features', json={'title': 'old', 'request': 'x'}).get_json()['slug']
        plan = self.root / slug / 'plan.md'
        plan.write_text('# Plan: old\n\nreal content\n', encoding='utf-8')
        self.assertNotIn('plan.md', self.tree_paths(slug))
        self.assertEqual(plan.read_text(encoding='utf-8'), '# Plan: old\n\nreal content\n')

    def test_title_of_a_new_feature_comes_from_its_checklist_heading(self):
        slug = self.client.post('/api/features', json={'title': 'Nice Title', 'request': 'x'}).get_json()['slug']
        rows = self.client.get('/api/features').get_json()
        self.assertEqual([r['title'] for r in rows if r['slug'] == slug], ['Nice Title'])


if __name__ == '__main__':
    unittest.main()
