"""Tests for POST /api/repos/create visibility handling: an invalid visibility or name is a 400 with the reason and never
reaches the command runner; 'public' and 'private' reach gh with the matching flag; a create writes no repo URL and no raw gh
output to the log. The command runner and the registry are faked in a temp dir. Plain unittest; skipped where flask or
markdown is not installed."""
import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from server import app as appmod
    from server.core import filing, repo_create
except ImportError:
    appmod = None


class FakeRunner:
    """Records every command. 'git init' makes the .git folder; 'gh repo create' returns gh_rc and gh_stderr."""

    def __init__(self, gh_rc=0, gh_stderr=""):
        self.calls = []
        self.gh_rc = gh_rc
        self.gh_stderr = gh_stderr

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))
        if cmd[:2] == ["git", "init"]:
            (Path(cmd[-1]) / ".git").mkdir(parents=True, exist_ok=True)
        if cmd[:3] == ["gh", "repo", "create"] and self.gh_rc:
            return SimpleNamespace(returncode=self.gh_rc, stdout="", stderr=self.gh_stderr)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def gh_calls(self):
        return [c for c in self.calls if c[:3] == ["gh", "repo", "create"]]


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


@unittest.skipIf(appmod is None, "flask and markdown are not installed")
class RepoCreateVisibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = Path(tmp.name)
        self.repos = t / "repos"
        self.repos.mkdir()
        self.reg = t / "projects.json"
        self.reg.write_text(json.dumps([]))
        core = t / "am"
        core.mkdir()
        (core / "task-domains.json").write_text("{}")

        self.runner = FakeRunner()
        saved = (repo_create.runner, filing.AM_CORE, os.environ.get("FEATUREFORGE_PROJECTS"),
                 os.environ.get("FEATUREFORGE_REPOS_ROOT"))
        repo_create.runner, filing.AM_CORE = self.runner, core
        os.environ["FEATUREFORGE_PROJECTS"] = str(self.reg)
        os.environ["FEATUREFORGE_REPOS_ROOT"] = str(self.repos)
        repo_create._unreg_cache.clear()

        def restore():
            repo_create.runner, filing.AM_CORE = saved[0], saved[1]
            for k, v in (("FEATUREFORGE_PROJECTS", saved[2]), ("FEATUREFORGE_REPOS_ROOT", saved[3])):
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            repo_create._unreg_cache.clear()
        self.addCleanup(restore)

        self.client = appmod.create_app(t / "features").test_client()

    def _post(self, body):
        return self.client.post("/api/repos/create", json=dict({"confirm": True}, **body))

    def test_invalid_visibility_is_400_with_reason_and_gh_is_never_called(self):
        r = self._post({"name": "new-repo", "visibility": "internal"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("visibility is 'private' or 'public'", r.get_json()["error"])
        self.assertEqual(self.runner.calls, [])

    def test_invalid_name_is_400_with_reason_and_runner_is_never_called(self):
        r = self._post({"name": "bad name!", "visibility": "private"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("a repo name is letters, digits, dots, dashes and underscores", r.get_json()["error"])
        self.assertEqual(self.runner.calls, [])

    def test_public_reaches_gh_with_public_flag(self):
        r = self._post({"name": "new-repo", "visibility": "public"})
        self.assertEqual(r.status_code, 200)
        gh = self.runner.gh_calls()
        self.assertEqual(len(gh), 1)
        self.assertIn("--public", gh[0])
        self.assertNotIn("--private", gh[0])

    def test_private_reaches_gh_with_private_flag(self):
        r = self._post({"name": "new-repo", "visibility": "private"})
        self.assertEqual(r.status_code, 200)
        gh = self.runner.gh_calls()
        self.assertEqual(len(gh), 1)
        self.assertIn("--private", gh[0])
        self.assertNotIn("--public", gh[0])

    def test_log_has_no_repo_url_and_no_raw_gh_output(self):
        self.runner = FakeRunner(gh_rc=1, gh_stderr="https://github.com/Grimmethy/new-repo: boom")
        repo_create.runner = self.runner
        handler = _ListHandler()
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        r = self._post({"name": "new-repo", "visibility": "private"})
        self.assertEqual(r.status_code, 400)
        for msg in handler.messages:
            self.assertNotIn("https://", msg)
            self.assertNotIn("github.com", msg)
            self.assertNotIn("boom", msg)


if __name__ == "__main__":
    unittest.main()
