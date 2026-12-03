"""Tests for server/core/grill_model.py (the choice: local first, a cloud lane only when one is available) and for
grill.start() using it. Plain unittest; the chat plugin and the dashboard are fakes."""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill, grill_model, store

LOCAL_UP = {"ok": True, "why": "the chat plugin answers"}
LOCAL_DOWN = {"ok": False, "why": "the chat plugin is unavailable (refused)"}
LANE_UP = {"ok": True, "why": "1 cloud lane(s) active or idle", "model": "sonnet"}
LANE_DOWN = {"ok": False, "why": "no cloud lane is switched on (10 lanes, none active or idle)", "model": "sonnet"}


def facts(local, cloud, override=None):
    return {"override": override, "local": local, "cloud": cloud}


class ChooseTests(unittest.TestCase):
    def test_local_up_is_local_even_when_a_lane_is_up(self):
        c = grill_model.choose(facts(LOCAL_UP, LANE_UP))
        self.assertEqual((c["provider"], c["model"]), ("local", "ornith:35b"))

    def test_local_down_and_a_healthy_lane_is_claude(self):
        c = grill_model.choose(facts(LOCAL_DOWN, LANE_UP))
        self.assertEqual((c["provider"], c["model"]), ("claude", "sonnet"))
        self.assertIn("local unavailable", c["reason"])

    def test_both_down_is_a_refusal_naming_both_reasons(self):
        c = grill_model.choose(facts(LOCAL_DOWN, LANE_DOWN))
        self.assertIsNone(c["provider"])
        self.assertIsNone(c["model"])
        self.assertTrue(c["reason"].startswith("refused:"))
        self.assertIn(LOCAL_DOWN["why"], c["reason"])
        self.assertIn(LANE_DOWN["why"], c["reason"])

    def test_override_claude_is_honoured_while_local_is_up(self):
        c = grill_model.choose(facts(LOCAL_UP, LANE_DOWN, override="claude"))
        self.assertEqual(c["provider"], "claude")
        self.assertIn("owner override", c["reason"])

    def test_override_local_falls_back_to_a_lane_when_local_is_down(self):
        self.assertEqual(grill_model.choose(facts(LOCAL_DOWN, LANE_UP, override="local"))["provider"], "claude")

    def test_the_local_model_name_comes_from_the_environment(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"FEATUREFORGE_LOCAL_MODEL": "other:1b"}):
            self.assertEqual(grill_model.choose(facts(LOCAL_UP, LANE_DOWN))["model"], "other:1b")

    def test_local_down_with_lane_up_takes_the_lane_on_ok_alone(self):
        c = grill_model.choose(facts(LOCAL_DOWN, LANE_UP))
        self.assertEqual(c["provider"], "claude")

    def test_override_claude_is_honoured_while_local_is_up_with_lane_up(self):
        c = grill_model.choose(facts(LOCAL_UP, LANE_UP, override="claude"))
        self.assertEqual(c["provider"], "claude")
        self.assertIn("owner override", c["reason"])


class FakeServices:
    """Answers the three dashboard routes and the chat plugin's /healthz; records every path asked."""
    def __init__(self, healthz=True, lane_states=("switchedOff",), available=True, dashboard_down=False):
        self.asked = []
        self.healthz, self.lane_states, self.available, self.dashboard_down = healthz, lane_states, available, dashboard_down

    def __call__(self, req, timeout=None):
        path = "/" + req.full_url.split("://", 1)[1].split("/", 1)[1]
        self.asked.append(path)
        if path == "/healthz":
            if self.healthz is None:
                raise urllib.error.URLError("connection refused")
            return io.BytesIO(json.dumps({"ok": self.healthz}).encode())
        if self.dashboard_down:
            raise urllib.error.URLError("timed out")
        body = {"/api/cloud-dial": {"available": self.available, "lanes": [{"id": f"l{i}", "state": s} for i, s in enumerate(self.lane_states)]},
                "/api/settings/claude": {"model": "opus"}}[path]
        return io.BytesIO(json.dumps(body).encode())


class GatherTests(unittest.TestCase):
    def gather(self, fake, override=None):
        saved = grill_model._urlopen
        grill_model._urlopen = fake
        self.addCleanup(lambda: setattr(grill_model, "_urlopen", saved))
        return REAL_GATHER(override)

    def test_local_up_does_not_ask_the_dashboard(self):
        fake = FakeServices()
        f = self.gather(fake)
        self.assertTrue(f["local"]["ok"])
        self.assertEqual(fake.asked, ["/healthz"])
        self.assertIn("not checked", f["cloud"]["why"])

    def test_chat_plugin_down_and_an_idle_lane(self):
        f = self.gather(FakeServices(healthz=None, lane_states=("switchedOff", "idle")))
        self.assertFalse(f["local"]["ok"])
        self.assertEqual((f["cloud"]["ok"], f["cloud"]["model"]), (True, "opus"))

    def test_all_lanes_switched_off_is_not_available(self):
        f = self.gather(FakeServices(healthz=False, lane_states=("switchedOff", "limited", "stale")))
        self.assertFalse(f["cloud"]["ok"])
        self.assertIn("3 lanes", f["cloud"]["why"])

    def test_dial_not_available_is_not_available(self):
        self.assertFalse(self.gather(FakeServices(healthz=False, lane_states=("active",), available=False))["cloud"]["ok"])

    def test_dashboard_down_is_not_available_and_does_not_raise(self):
        f = self.gather(FakeServices(healthz=False, dashboard_down=True))
        self.assertFalse(f["cloud"]["ok"])
        self.assertIn("dashboard is unavailable", f["cloud"]["why"])

    def test_override_claude_asks_the_dashboard_even_when_local_is_up(self):
        fake = FakeServices(lane_states=("active",))
        self.assertTrue(self.gather(fake, override="claude")["cloud"]["ok"])
        self.assertIn("/api/cloud-dial", fake.asked)

    def test_cloud_facts_asks_only_cloud_dial_and_settings_claude(self):
        fake = FakeServices(lane_states=("active",))
        saved = grill_model._urlopen
        grill_model._urlopen = fake
        self.addCleanup(lambda: setattr(grill_model, "_urlopen", saved))
        grill_model.cloud_facts()
        without_healthz = [p for p in fake.asked if p != "/healthz"]
        self.assertEqual(set(without_healthz), {"/api/cloud-dial", "/api/settings/claude"})


REAL_GATHER = grill_model.gather      # taken at import, before the shared fixture replaces it for each test


class ParseModelOverrideTests(unittest.TestCase):
    def test_valid_provider_model(self):
        self.assertEqual(grill_model.parse_model_override("claude:opus"), ("claude", "opus"))

    def test_valid_provider_model_with_extra_colons(self):
        # partition keeps everything after the first colon in model
        self.assertEqual(grill_model.parse_model_override("claude:op1:beta"), ("claude", "op1:beta"))

    def test_missing_colon_returns_none_none(self):
        self.assertEqual(grill_model.parse_model_override("claude"), (None, None))

    def test_empty_string_returns_none_none(self):
        self.assertEqual(grill_model.parse_model_override(""), (None, None))

    def test_none_returns_none_none(self):
        self.assertEqual(grill_model.parse_model_override(None), (None, None))

    def test_whitespace_is_stripped(self):
        self.assertEqual(grill_model.parse_model_override("  claude : opus  "), ("claude", "opus"))

    def test_empty_provider_returns_none_for_provider(self):
        self.assertEqual(grill_model.parse_model_override(":opus"), (None, "opus"))

    def test_empty_model_returns_none_for_model(self):
        self.assertEqual(grill_model.parse_model_override("claude:"), ("claude", None))


class CloudFactsModelOverrideTests(unittest.TestCase):
    def test_model_override_is_used_when_present(self):
        fake = FakeServices(healthz=None, lane_states=("active",), available=True)
        saved = grill_model._urlopen
        grill_model._urlopen = fake
        self.addCleanup(lambda: setattr(grill_model, "_urlopen", saved))
        result = grill_model.cloud_facts(model_override="claude:haiku")
        self.assertEqual(result["model"], "haiku")

    def test_model_override_invalid_format_falls_back_to_dashboard(self):
        fake = FakeServices(healthz=None, lane_states=("active",), available=True)
        saved = grill_model._urlopen
        grill_model._urlopen = fake
        self.addCleanup(lambda: setattr(grill_model, "_urlopen", saved))
        result = grill_model.cloud_facts(model_override="no-colon-here")
        self.assertEqual(result["model"], "opus")  # from FakeServices /api/settings/claude

    def test_model_override_none_uses_dashboard(self):
        fake = FakeServices(healthz=None, lane_states=("active",), available=True)
        saved = grill_model._urlopen
        grill_model._urlopen = fake
        self.addCleanup(lambda: setattr(grill_model, "_urlopen", saved))
        result = grill_model.cloud_facts(model_override=None)
        self.assertEqual(result["model"], "opus")  # from FakeServices /api/settings/claude


class FakeChat:
    def __init__(self):
        self.calls = []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data.decode()) if req.data else None
        self.calls.append((req.get_method(), "/" + req.full_url.split("://", 1)[1].split("/", 1)[1], body))
        return io.BytesIO(json.dumps({"id": "chat-9-xyz"}).encode())


class StartUsesTheChoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.root.mkdir()
        self.slug = store.create_feature("Thing", "repo: x\nwhat", self.root)
        self.fake = FakeChat()
        saved = grill._urlopen
        grill._urlopen = self.fake
        self.addCleanup(lambda: setattr(grill, "_urlopen", saved))

    def set_facts(self, local, cloud):
        self.overrides = []
        saved = grill_model.gather
        grill_model.gather = lambda override=None: (self.overrides.append(override) or facts(local, cloud, override))
        self.addCleanup(lambda: setattr(grill_model, "gather", saved))

    def test_local_chosen_opens_a_read_only_local_session_with_no_swap(self):
        self.set_facts(LOCAL_UP, LANE_UP)
        meta = grill.start(self.slug, root=self.root)
        self.assertEqual(self.fake.calls, [("POST", "/api/chat/new", {"provider": "local", "readOnly": True, "grill": True})])
        self.assertEqual((meta["provider"], meta["model"], meta["account"]), ("local", "ornith:35b", None))
        saved = grill.load_meta(self.slug, "chat-9-xyz", self.root)
        self.assertEqual((saved["provider"], saved["model"], saved["modelReason"]), ("local", "ornith:35b", "local model available"))

    def test_claude_chosen_opens_a_read_only_claude_session_and_swaps_the_account(self):
        self.set_facts(LOCAL_DOWN, LANE_UP)
        meta = grill.start(self.slug, root=self.root)
        self.assertEqual(self.fake.calls[0], ("POST", "/api/chat/new", {"provider": "claude", "readOnly": True, "grill": True}))
        self.assertEqual(self.fake.calls[1], ("POST", "/api/chat/chat-9-xyz/swap", {"provider": "claude", "account": "claude-main"}))
        self.assertEqual((meta["provider"], meta["model"], meta["account"]), ("claude", "sonnet", "claude-main"))

    def test_a_refusal_is_a_grill_error_before_any_chat_call(self):
        self.set_facts(LOCAL_DOWN, LANE_DOWN)
        with self.assertRaises(grill.GrillError) as ctx:
            grill.start(self.slug, root=self.root)
        self.assertIn("refused:", str(ctx.exception))
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(grill.list_sessions(self.slug, self.root), [])

    def test_the_override_is_passed_to_the_choice(self):
        self.set_facts(LOCAL_UP, LANE_UP)
        self.assertEqual(grill.start(self.slug, root=self.root, provider="claude")["provider"], "claude")
        self.assertEqual(self.overrides, ["claude"])


    def test_the_start_route_passes_a_valid_provider_and_drops_anything_else(self):
        try:
            from server import app as appmod
        except ImportError:
            self.skipTest("flask and markdown are not installed")
        self.set_facts(LOCAL_UP, LANE_UP)
        client = appmod.create_app(self.root).test_client()
        r = client.post("/api/grill/start", json={"feature": self.slug, "provider": "claude"})
        self.assertEqual((r.status_code, r.get_json()["provider"]), (201, "claude"))
        r = client.post("/api/grill/start", json={"feature": self.slug, "provider": "gpt"})
        self.assertEqual((r.status_code, r.get_json()["provider"]), (201, "local"))
        self.assertEqual(self.overrides, ["claude", None])


if __name__ == "__main__":
    unittest.main()
