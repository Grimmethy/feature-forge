"""Shared pytest setup. The Grill asks grill_model which model answers a session, and grill_model asks the chat
plugin and the dashboard over HTTP. No test may reach those services, so every test gets fixed facts by default:
a cloud lane is available and local is not, which is what the older grill tests (written when the Grill was
claude only) describe. A test that is about the choice sets grill_model.gather itself."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill_model  # noqa: E402

CLOUD_ONLY = {"local": {"ok": False, "why": "test default: local off"},
              "cloud": {"ok": True, "why": "test default: 1 cloud lane(s) active or idle", "paused": False, "model": "sonnet"}}


@pytest.fixture(autouse=True)
def _no_real_model_facts(monkeypatch):
    monkeypatch.setattr(grill_model, "gather", lambda override=None: {"override": override, **CLOUD_ONLY})
    monkeypatch.setattr(grill_model, "_urlopen", _refuse_network)


def _refuse_network(*args, **kwargs):
    raise AssertionError("a test reached the chat plugin or the dashboard through grill_model")
