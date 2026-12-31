"""Route tests for GET /api/repos and POST /api/repos/create with the repo index cache."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app import create_app
from server.core import grill, repo_create, repo_index_cache


class RepoIndexCacheRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo_index_cache.clear_repo_index_cache()
        self.addCleanup(repo_index_cache.clear_repo_index_cache)
        self.repos = [{"name": "alpha"}]
        self.scan = mock.Mock(side_effect=lambda *a, **k: list(self.repos))
        p_index = mock.patch.object(grill, "repo_index", self.scan)
        p_reg = mock.patch.object(repo_create, "_registered_names", return_value={"alpha"})
        p_index.start()
        self.addCleanup(p_index.stop)
        p_reg.start()
        self.addCleanup(p_reg.stop)
        self.app = create_app(root=Path(tmp.name))
        self.client = self.app.test_client()

    def test_repos_rows_keep_registered_boolean(self):
        resp = self.client.get("/api/repos")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertIsInstance(body, list)
        self.assertEqual(body, [{"name": "alpha", "registered": True}])

    def test_successful_create_clears_cache(self):
        self.assertEqual(self.client.get("/api/repos").get_json(), [{"name": "alpha", "registered": True}])
        self.repos.append({"name": "beta"})
        create = mock.Mock(return_value=["step one"])
        with mock.patch.object(repo_create, "create", create):
            resp = self.client.post("/api/repos/create", json={"name": "beta", "confirm": True})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json(), {"steps": ["step one"]})
        create.assert_called_once()
        names = [r["name"] for r in self.client.get("/api/repos").get_json()]
        self.assertEqual(names, ["alpha", "beta"])

    def test_refused_create_keeps_cache(self):
        self.client.get("/api/repos")
        self.client.get("/api/repos")
        self.assertEqual(self.scan.call_count, 1)
        create = mock.Mock()
        with mock.patch.object(repo_create, "create", create):
            resp = self.client.post("/api/repos/create", json={"name": "beta"})
        self.assertEqual(resp.status_code, 400)
        create.assert_not_called()
        self.client.get("/api/repos")
        self.assertEqual(self.scan.call_count, 1)


if __name__ == "__main__":
    unittest.main()
