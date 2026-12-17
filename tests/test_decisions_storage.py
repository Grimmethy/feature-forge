"""Tests for server/core/decisions.py: round trip, validation, and save event."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from unittest import mock

import pytest

# The conftest adds the repo root to sys.path, so server.core is importable.
from server.core import decisions  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clean_decisions_dir(tmp_path, monkeypatch):
    """Point decisions storage at a fresh temp directory for every test."""
    real_dir = decisions._DECISIONS_DIR
    fake_dir = str(tmp_path / "decisions")
    os.makedirs(fake_dir, exist_ok=True)
    monkeypatch.setattr(decisions, "_DECISIONS_DIR", fake_dir)
    # In tests every slug is considered valid (no real feature folders).
    monkeypatch.setattr(decisions, "_entry_exists", lambda slug: bool(slug))
    # Also reset handlers between tests.
    decisions._HANDLERS.clear()
    yield
    # Restore the real dir so the cleanup doesn't leak.
    monkeypatch.setattr(decisions, "_DECISIONS_DIR", real_dir)


def _make_entry(slug: str = "my-feature", *, items=None, group=None):
    touches = {"slug": slug}
    if items:
        touches["item_ids"] = items
    if group:
        touches["group"] = group
    return {"text": "Do the thing", "touches": touches, "decided_by": "owner",
            "date": "2026-01-01T00:00:00Z", "class": "normal"}


# ---------------------------------------------------------------------------
# Round-trip
# ---------------------------------------------------------------------------

class TestRoundTrip:
    def test_save_and_load_returns_same_payload(self):
        dec = _make_entry("roundtrip-feat")
        record = decisions.save_list("Test list", [dec], owner="owner")
        loaded = decisions.load_list(record["id"])
        assert loaded["title"] == "Test list"
        assert loaded["mode"] == "shadow"
        assert loaded["model"] == "cloud"
        assert loaded["decisions"] == [dec]
        assert loaded["id"] == record["id"]

    def test_save_creates_json_file(self):
        record = decisions.save_list("F", [_make_entry("file-feat")], owner="owner")
        path = os.path.join(decisions._DECISIONS_DIR, f"{record['id']}.json")
        assert os.path.isfile(path)
        with open(path) as fh:
            data = json.load(fh)
        assert data["title"] == "F"

    def test_list_lists_includes_saved(self):
        decisions.save_list("A", [_make_entry("ll-a")], owner="owner")
        decisions.save_list("B", [_make_entry("ll-b")], owner="owner")
        items = decisions.list_lists()
        titles = {it["title"] for it in items}
        assert titles == {"A", "B"}

    def test_load_missing_raises(self):
        with pytest.raises(FileNotFoundError):
            decisions.load_list("does-not-exist-abc123")

    def test_custom_list_id(self):
        record = decisions.save_list(
            "X", [_make_entry("cust-feat")], owner="owner", list_id="custom-id"
        )
        assert record["id"] == "custom-id"
        path = os.path.join(decisions._DECISIONS_DIR, "custom-id.json")
        assert os.path.isfile(path)


# ---------------------------------------------------------------------------
# Validation errors
# ---------------------------------------------------------------------------

class TestValidation:
    def test_empty_text_rejected(self):
        dec = _make_entry("x")
        dec["text"] = ""
        with pytest.raises(decisions.DecisionValidationError, match="non-empty"):
            decisions.save_list("T", [dec], owner="owner")

    def test_missing_slug_rejected(self):
        dec = _make_entry("x")
        dec["touches"] = {}  # no slug, no group
        with pytest.raises(decisions.DecisionValidationError, match="touches"):
            decisions.save_list("T", [dec], owner="owner")

    def test_unknown_slug_rejected(self, tmp_path, monkeypatch):
        # Bypass the autouse monkeypatch by restoring the real _entry_exists.
        monkeypatch.setattr(
            decisions, "_entry_exists",
            lambda slug: os.path.isdir(os.path.join(str(tmp_path), "features", slug)),
        )
        dec = _make_entry("ghost-feature")
        with pytest.raises(decisions.DecisionValidationError, match="does not match"):
            decisions.save_list("T", [dec], owner="owner")

    def test_invalid_class_rejected(self):
        dec = _make_entry("v-feat")
        dec["class"] = "bogus"
        with pytest.raises(decisions.DecisionValidationError, match="class"):
            decisions.save_list("T", [dec], owner="owner")

    def test_hard_stop_by_non_owner_rejected(self):
        dec = _make_entry("hs-feat")
        dec["class"] = "hard-stop"
        dec["decided_by"] = "not-owner"
        with pytest.raises(decisions.DecisionValidationError, match="owner"):
            decisions.save_list("T", [dec], owner="owner")

    def test_hard_stop_by_owner_accepted(self):
        dec = _make_entry("ho-feat")
        dec["class"] = "hard-stop"
        dec["decided_by"] = "owner"
        record = decisions.save_list("T", [dec], owner="owner")
        assert record["decisions"][0]["class"] == "hard-stop"

    def test_invalid_mode_rejected(self):
        dec = _make_entry("m-feat")
        with pytest.raises(decisions.DecisionValidationError, match="mode"):
            decisions.save_list("T", [dec], mode="warp", owner="owner")

    def test_empty_title_rejected(self):
        dec = _make_entry("t-feat")
        with pytest.raises(decisions.DecisionValidationError, match="title"):
            decisions.save_list("", [dec], owner="owner")


# ---------------------------------------------------------------------------
# Save event
# ---------------------------------------------------------------------------

class TestSaveEvent:
    def test_save_emits_decision_list_saved_once(self):
        calls = []

        def handler(record):
            calls.append(record)

        decisions.register_handler("decision-list-saved", handler)
        try:
            decisions.save_list("T", [_make_entry("ev-feat")], owner="owner")
        finally:
            decisions.unregister_handler("decision-list-saved", handler)

        assert len(calls) == 1
        assert calls[0]["title"] == "T"

    def test_unregister_prevents_further_calls(self):
        calls = []

        def handler(record):
            calls.append(record)

        decisions.register_handler("decision-list-saved", handler)
        decisions.unregister_handler("decision-list-saved", handler)
        decisions.save_list("T", [_make_entry("u-feat")], owner="owner")
        assert calls == []

    def test_multiple_handlers_each_called_once(self):
        order = []

        def h1(record):
            order.append("h1")

        def h2(record):
            order.append("h2")

        decisions.register_handler("decision-list-saved", h1)
        decisions.register_handler("decision-list-saved", h2)
        try:
            decisions.save_list("T", [_make_entry("mh-feat")], owner="owner")
        finally:
            decisions.unregister_handler("decision-list-saved", h1)
            decisions.unregister_handler("decision-list-saved", h2)

        assert order == ["h1", "h2"]

    def test_handler_exception_does_not_break_save(self):
        def bad_handler(record):
            raise RuntimeError("boom")

        decisions.register_handler("decision-list-saved", bad_handler)
        try:
            record = decisions.save_list("T", [_make_entry("eb-feat")], owner="owner")
        finally:
            decisions.unregister_handler("decision-list-saved", bad_handler)

        # Save should still succeed and file should exist.
        assert os.path.isfile(
            os.path.join(decisions._DECISIONS_DIR, f"{record['id']}.json")
        )


# ---------------------------------------------------------------------------
# suggest_hard_stop
# ---------------------------------------------------------------------------

class TestSuggestHardStop:
    def test_money_keyword_triggers_suggestion(self):
        dec = _make_entry("s-feat")
        dec["text"] = "Spent too much money on this"
        record = decisions.save_list("T", [dec], owner="owner")
        assert record["suggest_hard_stop"] == "money"

    def test_no_keyword_returns_none(self):
        dec = _make_entry("sn-feat")
        dec["text"] = "Just do the normal thing"
        record = decisions.save_list("T", [dec], owner="owner")
        assert record["suggest_hard_stop"] is None

    def test_suggestion_does_not_set_hard_stop(self):
        dec = _make_entry("sd-feat")
        dec["text"] = "money issue"
        dec["class"] = "normal"
        dec["decided_by"] = "not-owner"
        record = decisions.save_list("T", [dec], owner="owner")
        assert record["decisions"][0]["class"] == "normal"
