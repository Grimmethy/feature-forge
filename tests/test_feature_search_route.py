"""FF-4 "Search now": the routes, the run files shared with the overseer, one run per slug, the event stream and "Search all filtered".

Every test uses a temp features folder, a temp HOME (so a temp state dir) and a temp stand-in for the agent-manager checkout whose
scripts/feature-search.js is tests/fixtures/fake-feature-search.js: the real command line runs, but no search and no model."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))

from server.core import feature_search_runner as fsr  # noqa: E402

try:
    from server.app import create_app
except ImportError:  # flask/markdown missing
    create_app = None

FAKE = Path(__file__).resolve().parent / "fixtures" / "fake-feature-search.js"
OVERSEER = Path("/media/model-cache/github/agent-manager-pipeline-ops/src/overseer-prior-art.js")
WAIT = 60          # a test must not hang when the code is wrong


@unittest.skipUnless(create_app and shutil.which("node") and hasattr(os, "pidfd_open"), "needs flask, node and Linux pidfd")
class SearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root, self.core, self.ctl, self.home = (self.tmp / n for n in ("features", "core", "ctl", "home"))
        for d in (self.root, self.core / "scripts", self.core / "src" / "search", self.ctl, self.home):
            d.mkdir(parents=True)
        shutil.copy(FAKE, self.core / "scripts" / "feature-search.js")
        (self.core / "src" / "search" / "b.js").write_text("b\n", encoding="utf-8")
        (self.core / "src" / "search" / "a.js").write_text("a\n", encoding="utf-8")
        (self.core / "agent-manager.env").write_text(f"FAKE_CTL={self.ctl}\n", encoding="utf-8")
        for slug in ("alpha", "beta", "gamma"):
            (self.root / slug).mkdir()
            (self.root / slug / "request.md").write_text(f"# {slug}\n", encoding="utf-8")
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "AGENT_MANAGER_CORE_REPO_ROOT": str(self.core)})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app(self.root)
        self.c = self.app.test_client()
        self.runner = self.app.extensions["feature_searches"]()
        self.state = self.home / ".local" / "state" / "agent-manager" / "prior-art-search"
        self.addCleanup(self.release_all)                 # runs before the temp folders go: no stand-in is left waiting

    def release(self, slug, mode="ok"):
        tmp = self.ctl / f"{slug}.tmp"
        tmp.write_text(mode, encoding="utf-8")
        os.replace(tmp, self.ctl / f"{slug}.go")

    def release_all(self):
        for slug in ("alpha", "beta", "gamma"):
            if not (self.ctl / f"{slug}.go").exists():
                self.release(slug)
        self.wait(lambda s: s["end"])                     # the queue
        for slug in ("alpha", "beta", "gamma"):
            self.wait(lambda s: s["end"], slug)           # and every single run: it still writes its exit file until then

    def wait(self, pred, slug=None):
        version = -1
        while True:
            new, snap = self.runner.next_snapshot(slug, version, WAIT)
            # checked before pred: an answer that only came because the wait timed out would hide a missing event
            self.assertNotEqual(new, version, f"no event for {WAIT} s: {snap}")
            if pred(snap):
                return snap
            version = new

    def ended(self, slug):
        return self.wait(lambda s: s["end"], slug)["feature"]

    def press(self, slug):
        return self.c.post(f"/api/features/{slug}/prior-art/search")

    def started(self):
        log = self.ctl / "started.log"
        return log.read_text().split() if log.exists() else []

    def panel(self, slug):
        return self.c.get(f"/api/features/{slug}/prior-art").get_json()

    def test_start_runs_the_command_and_a_second_press_is_refused_with_a_reason(self):
        self.assertEqual(self.panel("alpha")["run"], {"slug": "alpha", "state": "idle", "message": ""})
        r = self.press("alpha")
        self.assertEqual((r.status_code, r.get_json()["state"]), (202, "running"))
        pid = int((self.state / "alpha.pid").read_text())
        self.assertGreater(pid, 1)
        self.assertEqual((self.state / "alpha.sha").read_text().strip(), fsr.search_code_hash(str(self.core)))
        again = self.press("alpha")
        self.assertEqual(again.status_code, 409)
        self.assertIn("already running", again.get_json()["error"])
        self.assertEqual(int((self.state / "alpha.pid").read_text()), pid)
        self.release("alpha")
        self.assertEqual(self.ended("alpha")["state"], "done")
        self.assertEqual((self.state / "alpha.exit").read_text().strip(), "0")
        self.assertEqual(self.started(), ["alpha"])
        panel = self.panel("alpha")
        self.assertEqual((panel["state"], panel["total"], panel["run"]["state"]), ("done", 1, "done"))
        self.assertEqual(self.press("alpha").status_code, 202)          # an ended run can be searched again
        self.assertEqual(self.ended("alpha")["state"], "done")
        self.assertEqual(self.started(), ["alpha", "alpha"])

    def test_a_failed_run_says_why_and_can_be_retried(self):
        self.press("alpha")
        self.release("alpha", "exit2")
        end = self.ended("alpha")
        self.assertEqual(end["state"], "failed")
        self.assertIn("exit 2", end["message"])
        self.assertIn("feature-search: boom", end["message"])
        self.assertEqual(self.press("alpha").status_code, 202)

    def test_a_search_that_wrote_status_failed_is_failed_not_done(self):
        self.press("alpha")
        self.release("alpha", "failed")
        end = self.ended("alpha")
        self.assertEqual(end["state"], "failed")
        self.assertIn("status failed", end["message"])

    def test_the_event_stream_says_running_then_done_and_ends(self):
        self.press("alpha")
        stream = self.c.get("/api/feature-search/events?slug=alpha", buffered=False)
        self.assertEqual(stream.mimetype, "text/event-stream")
        chunks = iter(stream.response)
        read = lambda: json.loads(next(chunks).decode().removeprefix("data: "))
        first = read()
        self.assertEqual((first["feature"]["state"], first["end"]), ("running", False))
        self.release("alpha")
        last = read()
        while not last["end"]:
            last = read()
        self.assertEqual(last["feature"]["state"], "done")
        self.assertEqual(list(chunks), [])
        stream.close()

    def test_a_run_the_overseer_started_is_seen_refused_and_followed_to_its_end(self):
        self.state.mkdir(parents=True)
        exit_file = self.state / "alpha.exit"
        env = {**os.environ, "FEATURE_SEARCH_FEATURES_ROOT": str(self.root)}
        proc = subprocess.Popen(["bash", "-c", fsr.SCRIPT, "feature-search", str(self.core), "alpha", str(exit_file)], env=env)
        self.addCleanup(proc.wait, WAIT)
        self.addCleanup(self.release, "alpha")
        (self.state / "alpha.pid").write_text(f"{proc.pid}\n")
        self.assertEqual(self.panel("alpha")["run"]["state"], "running")
        self.assertEqual(self.press("alpha").status_code, 409)
        self.release("alpha")
        self.assertEqual(self.ended("alpha")["state"], "done")

    def test_a_pid_that_is_no_search_does_not_block_a_new_one(self):
        self.state.mkdir(parents=True)
        other = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        self.addCleanup(other.wait, WAIT)
        self.addCleanup(other.stdin.close)
        (self.state / "alpha.pid").write_text(f"{other.pid}\n")           # a pid reused after a reboot, no exit file
        run = self.panel("alpha")["run"]
        self.assertEqual(run["state"], "failed")
        self.assertIn("without an exit code", run["message"])
        self.assertEqual(self.press("alpha").status_code, 202)

    def test_missing_runner_or_env_is_refused_with_the_path(self):
        for name in ("agent-manager.env", "scripts/feature-search.js"):
            (self.core / name).rename(self.tmp / "aside")
            r = self.press("alpha")
            self.assertEqual(r.status_code, 503)
            self.assertIn(name, r.get_json()["error"])
            (self.tmp / "aside").rename(self.core / name)
        self.assertFalse((self.state / "alpha.pid").exists())

    def test_the_real_search_is_never_started_from_a_test(self):
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("spawned")):
            runner = fsr.Runner(self.root, self.state, fsr.CORE_DEFAULT)
            with self.assertRaises(fsr.SearchRefused):
                runner.start("alpha")

    def test_unknown_feature_and_bad_bodies(self):
        self.assertEqual(self.press("nope").status_code, 404)
        self.assertEqual(self.c.get("/api/feature-search/events?slug=nope").status_code, 404)
        for body in ({}, {"slugs": []}, {"slugs": "alpha"}, {"slugs": [1]}):
            self.assertEqual(self.c.post("/api/feature-search/all-filtered", json=body).status_code, 400, body)
        self.assertEqual(self.c.post("/api/feature-search/all-filtered", json={"slugs": ["alpha", "nope"]}).status_code, 404)
        self.assertEqual(self.started(), [])
        self.assertTrue(self.c.get("/api/feature-search").get_json()["end"])

    def test_search_all_runs_one_after_another_and_a_failure_does_not_stop_it(self):
        r = self.c.post("/api/feature-search/all-filtered", json={"slugs": ["alpha", "beta", "gamma", "alpha"]})
        self.assertEqual((r.status_code, r.get_json()), (202, {"queued": ["alpha", "beta", "gamma"], "refused": []}))
        batch = self.c.get("/api/feature-search").get_json()["batch"]
        self.assertEqual((batch["running"], batch["queued"], batch["total"], batch["finished"]), ("alpha", 2, 3, 0))
        self.assertFalse((self.state / "beta.pid").exists())
        self.assertEqual(self.panel("beta")["run"]["state"], "queued")
        self.assertIn("already queued", self.press("beta").get_json()["error"])
        again = self.c.post("/api/feature-search/all-filtered", json={"slugs": ["alpha", "gamma"]}).get_json()
        self.assertEqual((again["queued"], [x["slug"] for x in again["refused"]]), ([], ["alpha", "gamma"]))
        self.release("alpha", "exit2")
        self.assertEqual(self.wait(lambda s: s["batch"]["running"] != "alpha")["batch"]["running"], "beta")
        self.release("beta")
        self.release("gamma")
        batch = self.wait(lambda s: s["end"])["batch"]
        self.assertEqual((batch["total"], batch["finished"], batch["queued"]), (3, 3, 0))
        self.assertEqual([f["slug"] for f in batch["failed"]], ["alpha"])
        self.assertEqual(self.started(), ["alpha", "beta", "gamma"])
        self.assertEqual(self.c.post("/api/feature-search/all-filtered", json={"slugs": ["beta"]}).status_code, 202)
        batch = self.wait(lambda s: s["end"])["batch"]
        self.assertEqual((batch["total"], batch["finished"], batch["failed"]), (1, 1, []))       # a new run starts its own count

    def test_search_all_records_what_could_not_start_and_goes_on_to_the_end(self):
        self.c.post("/api/feature-search/all-filtered", json={"slugs": ["alpha", "beta", "gamma"]})
        with mock.patch.object(self.runner, "_spawn", side_effect=fsr.SearchRefused("The search runner is missing: x", 503)):
            self.release("alpha")
            batch = self.wait(lambda s: s["end"])["batch"]
        self.assertEqual((batch["finished"], [f["slug"] for f in batch["failed"]]), (3, ["beta", "gamma"]))
        self.assertIn("missing", batch["failed"][0]["reason"])

    @unittest.skipUnless(OVERSEER.is_file(), "the overseer checkout is not here")
    def test_command_and_code_hash_are_the_overseers(self):
        js = OVERSEER.read_text(encoding="utf-8")
        self.assertIn(f"const SCRIPT = '{fsr.SCRIPT}';", js)
        out = subprocess.run(["node", "-e", "process.stdout.write(require(process.argv[1]).searchCodeHash(process.argv[2]))",
                              str(OVERSEER), str(self.core)], capture_output=True, text=True, timeout=WAIT, check=True)
        self.assertEqual(out.stdout, fsr.search_code_hash(str(self.core)))
        state = subprocess.run(["node", "-e", "process.stdout.write(require(process.argv[1]).searchStateDir({HOME: process.argv[2]}))",
                                str(OVERSEER), str(self.home)], capture_output=True, text=True, timeout=WAIT, check=True)
        self.assertEqual(state.stdout, str(fsr.default_state_dir()))


if __name__ == "__main__":
    unittest.main()
