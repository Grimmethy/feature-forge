"""Tests for GET /api/features/similar (server/app.py similar), store.get_similar_features and filing.list_open_tasks.
Run: .venv/bin/python -m pytest server/tests/test_similar.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from server.app import create_app
except ImportError:
    create_app = None


@unittest.skipIf(create_app is None, 'flask and markdown are not installed')
class SimilarTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / 'features'
        self.root.mkdir()
        pipe = base / 'pipe'
        for state, name, title in (('adhoc', 't-adhoc', 'Adhoc open'), ('pending', 't-pending', 'Pending open'),
                                   ('review', 't-review', 'In review')):
            d = pipe / 'queue' / state
            d.mkdir(parents=True)
            (d / (name + '.json')).write_text(json.dumps({'id': name, 'title': title}), encoding='utf-8')
        projects = base / 'projects.json'
        projects.write_text(json.dumps([{'label': 'agent-manager', 'repoRoot': str(base / 'agent-manager'),
                                         'pipelineDir': str(pipe), 'domainsPath': str(pipe / 'task-domains.json')}]),
                            encoding='utf-8')
        patcher = mock.patch.dict(os.environ, {'FEATUREFORGE_PROJECTS': str(projects)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = create_app(self.root).test_client()

    def make(self, title, request):
        r = self.client.post('/api/features', json={'title': title, 'request': request})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['slug']

    def similar(self, **params):
        r = self.client.get('/api/features/similar', query_string=params)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_reworded_duplicate_ranks_ahead_of_weaker_and_unrelated(self):
        dup = self.make('Show features in rank order', 'list the features ordered by rank')
        weak = self.make('Rank badges', 'badges tint the cards')
        self.make('Tidy the header', 'colour of the top bar')
        out = self.similar(title='Order features by rank', text='list features in rank order')
        self.assertEqual([f['slug'] for f in out['features']], [dup, weak])
        self.assertEqual(set(out['features'][0]), {'title', 'slug', 'state', 'link', 'overlap'})
        self.assertNotIn('tasks', out)

    def test_exact_title_or_slug_match_is_excluded(self):
        self.make('Order features by rank', 'list the features')
        out = self.similar(title='Order features by rank', text='anything')
        self.assertEqual(out['features'], [])

    def test_open_tasks_only_when_repo_given(self):
        self.make('Show features in rank order', 'list the features')
        without = self.similar(title='Order features by rank', text='list features')
        self.assertNotIn('tasks', without)
        with_repo = self.similar(title='Order features by rank', text='list features', repo='agent-manager')
        self.assertEqual(sorted((t['id'], t['state']) for t in with_repo['tasks']),
                         [('t-adhoc', 'adhoc'), ('t-pending', 'pending')])

    def test_repo_line_in_text_selects_the_repo(self):
        out = self.similar(title='Order features', text='repo: agent-manager\nlist features')
        self.assertEqual(sorted(t['id'] for t in out['tasks']), ['t-adhoc', 't-pending'])

    def test_unknown_repo_gives_no_tasks(self):
        out = self.similar(title='Order features', text='list', repo='not-registered')
        self.assertEqual(out['tasks'], [])


if __name__ == '__main__':
    unittest.main()
