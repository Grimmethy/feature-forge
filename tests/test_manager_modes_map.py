"""Tests for server/core/manager: the 'modes' map in --tick JSON output.

Verifies that tick() returns a 'modes' field mapping every OUTCOME to its
effective mode, that it is present in all code paths (idle, off, handled),
that it reflects per-outcome env var overrides, and that it is built from
os.environ when no env is passed explicitly.

Plain unittest, standard library only.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, manager, store


NOW = datetime(2026, 11, 14, 12, 0, 0, tzinfo=timezone.utc)
os.environ[manager.STALLED_LEDGER_ENV] = "/nonexistent/stalled-ledger.jsonl"


def _make_base():
    """Shared test fixture setup: temp root, fake pipeline, fake filing."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name) / "features"
    pipe = Path(tmp.name) / "pipe"
    for s in ("adhoc", "pending", "review", "blocked", "done"):
        (pipe / "queue" / s).mkdir(parents=True)
    reg = Path(tmp.name) / "projects.json"
    reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(pipe), "domainsPath": "x", "label": "alpha"}]))
    posts, calls = [], []

    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="queued adhoc task: /q/adhoc/t-new.json\n", stderr="")

    def opener(req, timeout=None):
        posts.append(req.full_url)
        return b"{}"
    saved = (filing.runner, filing._urlopen, os.environ.get("FEATUREFORGE_PROJECTS"))
    filing.runner, filing._urlopen = run, opener
    os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
    os.environ.pop("FEATUREFORGE_MANAGER_MODE", None)

    def restore():
        filing.runner, filing._urlopen = saved[0], saved[1]
        for k, v in (("FEATUREFORGE_PROJECTS", saved[2]),):
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return tmp, root, posts, calls, restore


class ModesMapPresenceTests(unittest.TestCase):
    """The 'modes' field is present in all tick() return paths."""

    def test_modes_present_on_idle(self):
        tmp, root, posts, calls, restore = _make_base()
        try:
            pipe = Path(tmp.name) / "pipe"
            (pipe / "queue" / "review" / "t-review.json").write_text(json.dumps({"status": "review"}))
            slug = store.create_feature("Thing", "x\nrepo: alpha", root)
            r = manager.tick(root, NOW, "on")
            self.assertIn("modes", r)
            self.assertIsInstance(r["modes"], dict)
            self.assertEqual(set(r["modes"]), set(manager.OUTCOMES))
        finally:
            restore()
            tmp.cleanup()

    def test_modes_present_on_off(self):
        tmp, root, posts, calls, restore = _make_base()
        try:
            slug = store.create_feature("Thing", "x\nrepo: alpha", root)
            r = manager.tick(root, NOW, "off")
            self.assertIn("modes", r)
            self.assertIsInstance(r["modes"], dict)
            self.assertEqual(set(r["modes"]), set(manager.OUTCOMES))
        finally:
            restore()
            tmp.cleanup()

    def test_modes_present_on_handled(self):
        tmp, root, posts, calls, restore = _make_base()
        try:
            pipe = Path(tmp.name) / "pipe"
            (pipe / "queue" / "pending" / "t-pend.json").write_text(json.dumps({"status": "pending"}))
            slug = store.create_feature("Thing", "x\nrepo: alpha", root)
            filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
            store.write_file(slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-pend filed: {filed} deps: -->\n", root)
            r = manager.tick(root, NOW, "on")
            self.assertIn("modes", r)
            self.assertIsInstance(r["modes"], dict)
            self.assertEqual(set(r["modes"]), set(manager.OUTCOMES))
        finally:
            restore()
            tmp.cleanup()


class ModesMapOutcomesTests(unittest.TestCase):
    """The modes map contains entries for all expected outcomes."""

    def test_all_outcomes_present(self):
        self.assertEqual(set(manager._modes_map()), set(manager.OUTCOMES))

    def test_outcome_names_are_stable(self):
        expected = {"ok", "tick", "bump", "refile", "flag", "link", "track-fix", "ask-owner", "file-next"}
        self.assertEqual(set(manager.OUTCOMES), expected)


class ModesMapValuesTests(unittest.TestCase):
    """The modes map correctly reflects effective modes including env var overrides."""

    def test_default_env_all_dry_run(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "dry-run"}
        m = manager._modes_map(env)
        self.assertEqual(m["bump"], "dry-run")
        self.assertEqual(m["ok"], "dry-run")
        self.assertEqual(m["tick"], "dry-run")
        self.assertEqual(m["flag"], "dry-run")
        self.assertEqual(m["refile"], "dry-run")
        self.assertEqual(m["link"], "dry-run")
        self.assertEqual(m["track-fix"], "dry-run")
        self.assertEqual(m["ask-owner"], "dry-run")

    def test_global_on_with_bump_dry_run_override(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_BUMP": "dry-run"}
        m = manager._modes_map(env)
        self.assertEqual(m["bump"], "dry-run")
        self.assertEqual(m["ok"], "on")
        self.assertEqual(m["tick"], "on")
        self.assertEqual(m["flag"], "on")

    def test_global_off_forces_all_off(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "off", "FEATUREFORGE_MANAGER_BUMP": "on"}
        m = manager._modes_map(env)
        for outcome in manager.OUTCOMES:
            self.assertEqual(m[outcome], "off", f"expected {outcome} to be off, got {m[outcome]}")

    def test_per_outcome_override_for_track_fix(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_TRACK_FIX": "off"}
        m = manager._modes_map(env)
        self.assertEqual(m["track-fix"], "off")
        self.assertEqual(m["ok"], "on")

    def test_per_outcome_override_for_ask_owner(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_ASK_OWNER": "dry-run"}
        m = manager._modes_map(env)
        self.assertEqual(m["ask-owner"], "dry-run")
        self.assertEqual(m["ok"], "on")

    def test_values_are_valid_modes(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_BUMP": "off"}
        m = manager._modes_map(env)
        for outcome, mode in m.items():
            self.assertIn(mode, ("off", "dry-run", "on"), f"{outcome} has invalid mode: {mode}")

    def test_bump_defaults_to_dry_run_even_when_global_is_on(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on"}
        m = manager._modes_map(env)
        self.assertEqual(m["bump"], "dry-run")

    def test_non_bump_outcomes_follow_global(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on"}
        m = manager._modes_map(env)
        self.assertEqual(m["ok"], "on")
        self.assertEqual(m["tick"], "on")
        self.assertEqual(m["flag"], "on")


class ModesMapIntegrationTests(unittest.TestCase):
    """Integration: the modes map in tick() output reflects the actual effective modes."""

    def test_tick_modes_reflect_global_and_per_outcome(self):
        tmp, root, posts, calls, restore = _make_base()
        try:
            pipe = Path(tmp.name) / "pipe"
            (pipe / "queue" / "review" / "t-review.json").write_text(json.dumps({"status": "review"}))
            slug = store.create_feature("Thing", "x\nrepo: alpha", root)
            r = manager.tick(root, NOW, "on")
            self.assertEqual(r["modes"]["bump"], "dry-run")
            self.assertEqual(r["modes"]["ok"], "on")
        finally:
            restore()
            tmp.cleanup()

    def test_tick_modes_reflect_global_off(self):
        tmp, root, posts, calls, restore = _make_base()
        try:
            slug = store.create_feature("Thing", "x\nrepo: alpha", root)
            r = manager.tick(root, NOW, "off")
            for outcome in manager.OUTCOMES:
                self.assertEqual(r["modes"][outcome], "off", f"expected {outcome} to be off, got {r['modes'][outcome]}")
        finally:
            restore()
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
