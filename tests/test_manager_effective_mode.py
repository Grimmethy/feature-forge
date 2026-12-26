"""Tests for server/core/manager.effective_mode: per-outcome override, per-outcome default,
global-off clamp, and reduction clamp. Plain unittest, standard library only."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, manager, store


def _env(overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Fresh env dict with FEATUREFORGE_MANAGER_MODE set; apply overrides on top."""
    e = {"FEATUREFORGE_MANAGER_MODE": "dry-run"}
    if overrides:
        e.update(overrides)
    return e


class EffectiveModeTests(unittest.TestCase):
    """Direct unit tests on effective_mode(outcome, env)."""

    def test_per_outcome_override_bump_when_global_is_on(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_BUMP": "dry-run"})
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")

    def test_per_outcome_override_grill_when_global_is_on(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_GRILL": "off"})
        self.assertEqual(manager.effective_mode("grill", env), "off")

    def test_per_outcome_var_with_hyphen_outcome(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_TRACK_FIX": "dry-run"})
        self.assertEqual(manager.effective_mode("track-fix", env), "dry-run")

    def test_global_off_forces_off_regardless_of_per_outcome(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "off", "FEATUREFORGE_MANAGER_BUMP": "on"})
        self.assertEqual(manager.effective_mode("bump", env), "off")

    def test_global_off_forces_off_for_non_bump_outcome(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "off", "FEATUREFORGE_MANAGER_GRILL": "on"})
        self.assertEqual(manager.effective_mode("grill", env), "off")

    def test_reduction_global_dry_run_per_outcome_on_yields_dry_run(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "dry-run", "FEATUREFORGE_MANAGER_BUMP": "on"})
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")

    def test_reduction_global_off_per_outcome_dry_run_yields_off(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "off", "FEATUREFORGE_MANAGER_BUMP": "dry-run"})
        self.assertEqual(manager.effective_mode("bump", env), "off")

    def test_reduction_global_dry_run_per_outcome_off_keeps_off(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "dry-run", "FEATUREFORGE_MANAGER_BUMP": "off"})
        self.assertEqual(manager.effective_mode("bump", env), "off")

    def test_default_for_non_bump_outcome_follows_global(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on"})
        self.assertEqual(manager.effective_mode("grill", env), "on")

    def test_default_for_non_bump_outcome_dry_run_global(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "dry-run"})
        self.assertEqual(manager.effective_mode("grill", env), "dry-run")

    def test_default_for_bump_is_dry_run_when_no_per_outcome_and_global_is_on(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on"})
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")

    def test_invalid_per_outcome_value_falls_back_to_dry_run(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_BUMP": "banana"})
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")

    def test_invalid_global_mode_falls_back_to_dry_run(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "banana"})
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")

    def test_empty_per_outcome_value_uses_default(self):
        env = _env({"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_BUMP": ""})
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")

    def test_no_env_uses_defaults(self):
        env = {}
        self.assertEqual(manager.effective_mode("bump", env), "dry-run")
        self.assertEqual(manager.effective_mode("grill", env), "dry-run")


NOW = datetime(2026, 11, 14, 12, 0, 0, tzinfo=timezone.utc)


class TickEffectiveModeTests(unittest.TestCase):
    """Integration tests: tick() uses effective_mode, rows reflect effective mode, off skips row."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.pipe = self.tmp / "pipe"
        for s in ("adhoc", "pending", "review", "blocked", "done"):
            (self.pipe / "queue" / s).mkdir(parents=True)
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]))
        self.posts, self.calls = [], []
        none_managed = self.tmp / "no-managed.txt"                     # hermetic: no order.json in the tmp store
        none_managed.write_text("")
        patcher = mock.patch.dict(os.environ, {"FEATUREFORGE_MANAGED_FEATURES": str(none_managed)})
        patcher.start()
        self.addCleanup(patcher.stop)

        def run(cmd, **kw):
            self.calls.append(cmd)
            return SimpleNamespace(returncode=0, stdout="queued adhoc task: /q/adhoc/t-new.json\n", stderr="")

        def opener(req, timeout=None):
            if req.full_url.endswith("/api/critical"):                 # read by every wake-up; empty unless a test says otherwise
                return io.BytesIO(b'{"items": []}')
            self.posts.append(req.full_url)
            return io.BytesIO(b"{}")
        saved = (filing.runner, filing._urlopen, os.environ.get("FEATUREFORGE_PROJECTS"), os.environ.get("FEATUREFORGE_MANAGER_MODE"))
        filing.runner, filing._urlopen = run, opener
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        os.environ.pop("FEATUREFORGE_MANAGER_MODE", None)
        os.environ.pop("FEATUREFORGE_MANAGER_BUMP", None)

        def restore():
            filing.runner, filing._urlopen = saved[0], saved[1]
            for k, v in (("FEATUREFORGE_PROJECTS", saved[2]), ("FEATUREFORGE_MANAGER_MODE", saved[3])):
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.addCleanup(restore)
        self.slug = store.create_feature("Thing", "x\nrepo: alpha", self.root)
        filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-pend filed: {filed} deps: -->\n", self.root)

    def put(self, state, tid, rec):
        (self.pipe / "queue" / state / f"{tid}.json").write_text(json.dumps(rec))

    def ledger(self):
        p = self.root / ".manager-ledger.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def tick(self, mode=None, env_overrides=None):
        saved = {}
        if env_overrides:
            for k, v in env_overrides.items():
                if v is None:
                    saved[k] = os.environ.pop(k, None)
                else:
                    saved[k] = os.environ.get(k)
                    os.environ[k] = v
        try:
            return manager.tick(self.root, NOW, mode)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_bump_dry_run_with_global_on_and_per_outcome_dry_run(self):
        self.put("pending", "t-pend", {"status": "pending"})
        r = self.tick("on", {"FEATUREFORGE_MANAGER_BUMP": "dry-run"})
        self.assertEqual(r["outcome"], "bump")
        self.assertEqual(r["mode"], "dry-run")
        self.assertEqual(r["done"], "dry-run: nothing done")
        self.assertEqual(self.posts, [])

    def test_bump_off_with_global_on_and_per_outcome_off_skips_row(self):
        self.put("pending", "t-pend", {"status": "pending"})
        r = self.tick("on", {"FEATUREFORGE_MANAGER_BUMP": "off"})
        self.assertEqual(r["result"], "idle")
        self.assertEqual(self.ledger(), [])

    def test_row_mode_holds_effective_not_global(self):
        self.put("pending", "t-pend", {"status": "pending"})
        r = self.tick("on", {"FEATUREFORGE_MANAGER_BUMP": "dry-run"})
        rows = self.ledger()
        intent = next(x for x in rows if x["kind"] == "intent")
        self.assertEqual(intent["mode"], "dry-run")


if __name__ == "__main__":
    unittest.main()
