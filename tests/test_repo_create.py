"""Tests for server/core/repo_create.py with a fake command runner and temp folders: the plan, each step, skipping what is done,
stopping on a failure, the registry backup and the name check. Plain unittest, standard library only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, repo_create


class BuildCreateArgsTests(unittest.TestCase):
    """build_create_args is pure: it returns the gh argv and does no I/O."""

    def build(self, name, visibility=None):
        return repo_create.build_create_args(name, visibility, owner="Grimmethy", source="/src/brand-new")

    def test_public_adds_public_flag(self):
        argv = self.build("brand-new", "public")
        self.assertIn("--public", argv)
        self.assertNotIn("--private", argv)

    def test_private_adds_private_flag(self):
        argv = self.build("brand-new", "private")
        self.assertIn("--private", argv)
        self.assertNotIn("--public", argv)

    def test_missing_visibility_is_private(self):
        argv = self.build("brand-new")
        self.assertIn("--private", argv)
        self.assertNotIn("--public", argv)

    def test_other_visibility_is_refused(self):
        for bad in ("internal", "Public", "", "publc"):
            with self.subTest(visibility=bad):
                with self.assertRaises(repo_create.RepoCreateError):
                    self.build("brand-new", bad)

    def test_invalid_name_is_refused(self):
        for bad in ("", "../x", "a b", "-lead", "a/b", "name.git", None):
            with self.subTest(name=bad):
                with self.assertRaises(repo_create.RepoCreateError):
                    self.build(bad, "private")

    def test_argv_is_the_gh_repo_create_list(self):
        argv = self.build("brand-new", "public")
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[:4], ["gh", "repo", "create", "Grimmethy/brand-new"])
        self.assertEqual(argv[argv.index("--source") + 1], "/src/brand-new")
        self.assertEqual(argv[argv.index("--remote") + 1], "origin")
        self.assertIn("--push", argv)

    def test_no_io_happens(self):
        from unittest import mock
        with mock.patch.object(repo_create, "runner", side_effect=AssertionError("runner called")):
            self.build("brand-new", "public")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repos = self.tmp / "repos"
        self.repos.mkdir()
        self.reg = self.tmp / "projects.json"
        self.reg.write_text(json.dumps([{"repoRoot": "/r/old", "pipelineDir": "/p/old", "domainsPath": "/p/old/d.json", "label": "old"}]))
        self.core = self.tmp / "am"
        self.core.mkdir()
        (self.core / "task-domains.json").write_text('{"default": {}}')
        self.calls, self.fail_on = [], None

        def run(cmd, **kw):
            self.calls.append(cmd)
            if self.fail_on and self.fail_on in cmd:
                return SimpleNamespace(returncode=1, stdout="", stderr="boom")
            if cmd[:2] == ["git", "init"]:
                (Path(cmd[-1]) / ".git").mkdir(parents=True, exist_ok=True)
            if cmd[:2] == ["gh", "repo"]:
                self.origin = True
            if "get-url" in cmd:
                return SimpleNamespace(returncode=0 if getattr(self, "origin", False) else 1, stdout="", stderr="")
            if cmd[3:4] == ["log"]:
                return SimpleNamespace(returncode=0, stdout=getattr(self, "log_out", "12345+me@users.noreply.github.com\n12345+me@users.noreply.github.com\n"), stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        saved = (repo_create.runner, filing.AM_CORE, os.environ.get("FEATUREFORGE_PROJECTS"))
        repo_create.runner, filing.AM_CORE = run, self.core
        os.environ["FEATUREFORGE_PROJECTS"] = str(self.reg)

        def restore():
            repo_create.runner, filing.AM_CORE = saved[0], saved[1]
            if saved[2] is None:
                os.environ.pop("FEATUREFORGE_PROJECTS", None)
            else:
                os.environ["FEATUREFORGE_PROJECTS"] = saved[2]
        self.addCleanup(restore)

    def registry(self):
        return json.loads(self.reg.read_text())


class PlanTests(Base):
    def test_plan_lists_the_steps_and_does_nothing(self):
        steps = repo_create.plan("brand-new", self.repos)
        self.assertEqual([s["id"] for s in steps], ["git", "github", "register", "pipeline", "index"])
        self.assertFalse(any(s["done"] for s in steps))
        self.assertIn("Grimmethy/brand-new", steps[1]["text"])
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.registry()), 1)
        self.assertFalse((self.repos / "brand-new").exists())

    def test_bad_names_are_refused(self):
        for bad in ("", "../x", "a b", "-lead", "x" * 80, "a/b", "name.git", None, 5):
            with self.subTest(name=bad):
                with self.assertRaises(repo_create.RepoCreateError):
                    repo_create.plan(bad, self.repos)


class IndexStepTests(Base):
    """The wiki index of a new repo (the Agent Manager map writer, stood in for by the fake runner)."""

    def writer(self):
        command = self.core / "src" / "wiki-index" / "codebase-map.js"
        command.parent.mkdir(parents=True)
        command.write_text("// fake")
        return command

    def answering(self, code, stdout="", stderr="", error=None):
        inner = repo_create.runner

        def run(cmd, **kw):
            if cmd[:1] == ["node"]:
                self.calls.append(cmd)
                if error:
                    raise error
                return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)
            return inner(cmd, **kw)
        repo_create.runner = run

    def index_result(self):
        return repo_create.create("brand-new", self.repos)[-1]["result"]

    def test_the_writer_runs_for_the_new_repo_after_it_is_registered(self):
        command = self.writer()
        self.answering(0, 'noise\n{"mode": "on", "ok": true, "written": true}\n')
        self.assertEqual(self.index_result(), "done")
        self.assertEqual(self.calls[-1], ["node", str(command), str(self.repos / "brand-new"), "--pipeline-dir", str(self.repos / "brand-new-pipeline")])
        self.assertEqual(self.registry()[-1]["label"], "brand-new")

    def test_a_missing_writer_is_said_and_the_repo_is_still_created(self):
        self.assertIn("not indexed: no map writer at", self.index_result())
        self.assertEqual(self.registry()[-1]["label"], "brand-new")

    def test_a_failing_writer_is_said_with_its_reason(self):
        self.writer()
        self.answering(1, '{"mode": "on", "ok": false, "reason": "no remote"}\n')
        self.assertEqual(self.index_result(), "not indexed: no remote")
        self.answering(1, "", "boom")
        self.assertEqual(self.index_result(), "not indexed: boom")

    def test_a_writer_that_cannot_run_or_writes_nothing_is_said(self):
        self.writer()
        self.answering(0, error=OSError("no node"))
        self.assertIn("did not run: no node", self.index_result())
        self.answering(0, '{"mode": "dry-run", "ok": true, "written": false, "reason": "a map already exists"}')
        self.assertEqual(self.index_result(), "skipped: a map already exists")
        self.answering(0, '{"mode": "dry-run", "ok": true, "written": true}')
        self.assertEqual(self.index_result(), "done (dry run: nothing was published)")


class CreateTests(Base):
    def test_every_step_runs_in_order(self):
        steps = repo_create.create("brand-new", self.repos)
        self.assertEqual([s["result"] for s in steps][:4], ["done"] * 4)
        cmds = [" ".join(c[:3]) for c in self.calls if "get-url" not in c]
        self.assertEqual([c.split()[0] for c in cmds], ["git", "git", "git", "gh"])
        self.assertTrue((self.repos / "brand-new" / "README.md").is_file())
        gh = [c for c in self.calls if c[0] == "gh"][0]
        self.assertEqual(gh[:4], ["gh", "repo", "create", "Grimmethy/brand-new"])
        self.assertIn("--private", gh)

    def test_the_registry_entry_has_a_pipeline_and_pool_true_and_the_old_entries_survive(self):
        repo_create.create("brand-new", self.repos)
        reg = self.registry()
        self.assertEqual([p["label"] for p in reg], ["old", "brand-new"])
        new = reg[1]
        self.assertEqual((new["pool"], new["repoRoot"], new["pipelineDir"]), (True, str(self.repos / "brand-new"), str(self.repos / "brand-new-pipeline")))
        self.assertTrue((self.repos / "brand-new-pipeline" / "task-domains.json").is_file())
        self.assertTrue((self.repos / "brand-new-pipeline" / "queue" / "adhoc").is_dir())

    def test_the_registry_is_backed_up_before_it_changes(self):
        before = self.reg.read_text()
        repo_create.create("brand-new", self.repos)
        baks = list(self.tmp.glob("projects.json.bak-*-before-brand-new"))
        self.assertEqual(len(baks), 1)
        self.assertEqual(baks[0].read_text(), before)

    def test_steps_already_done_are_skipped_and_a_second_run_changes_nothing(self):
        repo_create.create("brand-new", self.repos)
        self.calls.clear()
        steps = repo_create.create("brand-new", self.repos)
        self.assertTrue(all(s["result"].startswith("skipped") for s in steps[:4]))  # the index step asks again; the writer keeps a map it finds
        self.assertEqual([c for c in self.calls if "get-url" not in c], [])
        self.assertEqual(len(self.registry()), 2)

    def test_a_failure_stops_the_run_and_later_steps_do_not_happen(self):
        self.fail_on = "gh"
        with self.assertRaisesRegex(repo_create.RepoCreateError, "creating the GitHub repo failed: boom"):
            repo_create.create("brand-new", self.repos)
        self.assertEqual(len(self.registry()), 1)
        self.assertFalse((self.repos / "brand-new-pipeline").exists())

    def test_an_unreadable_registry_stops_the_run_and_is_left_untouched(self):
        self.reg.write_text("not json")
        with self.assertRaisesRegex(repo_create.RepoCreateError, "cannot read the project registry"):
            repo_create.create("brand-new", self.repos)
        self.assertEqual(self.reg.read_text(), "not json")


if __name__ == "__main__":
    unittest.main()


class VisibilityTests(Base):
    def gh_call(self):
        return next(c for c in self.calls if c[:3] == ["gh", "repo", "create"])

    def test_the_default_is_private_in_the_plan_and_in_the_gh_call(self):
        github = next(s for s in repo_create.plan("brand-new", self.repos) if s["id"] == "github")
        self.assertIn("private GitHub repo", github["text"])
        repo_create.create("brand-new", self.repos)
        self.assertIn("--private", self.gh_call())
        self.assertNotIn("--public", self.gh_call())

    def test_public_is_said_in_the_plan_and_passed_to_gh(self):
        github = next(s for s in repo_create.plan("brand-new", self.repos, "public") if s["id"] == "github")
        self.assertIn("PUBLIC GitHub repo", github["text"])
        repo_create.create("brand-new", self.repos, "public")
        self.assertIn("--public", self.gh_call())
        self.assertNotIn("--private", self.gh_call())

    def test_a_public_repo_is_stopped_before_gh_when_a_commit_address_is_personal(self):
        self.log_out = "me@example.com\n12345+me@users.noreply.github.com\nOther@Example.org\n"
        with self.assertRaises(repo_create.RepoCreateError) as cm:
            repo_create.create("brand-new", self.repos, "public")
        self.assertIn("me@example.com", str(cm.exception))
        self.assertIn("Other@Example.org", str(cm.exception))
        self.assertNotIn("12345+me@users.noreply.github.com", str(cm.exception))
        self.assertFalse(any(c[:3] == ["gh", "repo", "create"] for c in self.calls), "gh must not run")
        self.assertIn("--format=%ae%n%ce", next(c for c in self.calls if c[3:4] == ["log"]), "author and committer addresses are both read")

    def test_a_private_repo_does_not_check_addresses(self):
        self.log_out = "me@example.com\n"
        repo_create.create("brand-new", self.repos)
        self.assertFalse(any(c[3:4] == ["log"] for c in self.calls))
        self.assertIn("--private", self.gh_call())

    def test_the_public_plan_says_the_address_check(self):
        github = next(s for s in repo_create.plan("brand-new", self.repos, "public") if s["id"] == "github")
        self.assertIn("users.noreply.github.com", github["text"])

    def test_any_other_value_is_refused_before_anything_runs(self):
        for bad in ("Public", "internal", "", None, True):
            with self.subTest(bad=bad):
                with self.assertRaises(repo_create.RepoCreateError):
                    repo_create.plan("brand-new", self.repos, bad)
                with self.assertRaises(repo_create.RepoCreateError):
                    repo_create.create("brand-new", self.repos, bad)
        self.assertEqual(self.calls, [])
