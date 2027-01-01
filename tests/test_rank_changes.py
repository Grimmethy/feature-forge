"""Tests for the rank-changes routes (GET /api/rank-changes, POST /api/rank-changes/undo) through create_app().

Each test has its own temp features folder and moves file; rank_push.push is replaced by a fake, so nothing
reaches the network.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.app import create_app  # noqa: E402
from server.core import pins, rank_push, store  # noqa: E402


def _now() -> datetime:
    return datetime.now().astimezone()


@pytest.fixture
def env(tmp_path, monkeypatch):
    root = tmp_path / "features"
    for title in ("Cherry", "Apple", "Banana"):
        store.create_feature(title, "x", root)
    store.write_order(root, ["cherry", "apple", "banana"])
    moves = tmp_path / "moves.jsonl"
    monkeypatch.setenv("PIPELINE_OPS_MOVES_PATH", str(moves))
    pushes = []
    monkeypatch.setattr(rank_push, "push", lambda r=None, now=None: pushes.append(r) or {"synced": True})
    client = create_app(root).test_client()
    return type("Env", (), {"root": root, "moves": moves, "pushes": pushes, "client": client})


def _write_rows(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_real_shape_row_is_returned(env):
    at = _now().isoformat()
    _write_rows(env.moves, [{"slug": "banana", "from": 3, "to": 1, "reason": "owner", "event": "reorder", "at": at}])
    resp = env.client.get("/api/rank-changes")
    assert resp.status_code == 200
    assert resp.get_json() == [{"entry_id": "banana", "old_rank": 3, "new_rank": 1, "old_index": None,
                                "reason": "owner", "event": "reorder", "at": at}]


def test_from_index_is_returned_as_old_index(env):
    _write_rows(env.moves, [{"slug": "banana", "from": 3, "to": 1, "fromIndex": 2, "at": _now().isoformat()}])
    assert env.client.get("/api/rank-changes").get_json()[0]["old_index"] == 2


def test_newest_first_and_only_local_today(env):
    now = _now()
    older = now - timedelta(seconds=30)
    yesterday = now - timedelta(days=1, minutes=5)
    _write_rows(env.moves, [
        {"slug": "apple", "from": 1, "to": 2, "at": older.isoformat()},
        {"slug": "cherry", "from": 2, "to": 1, "at": now.isoformat()},
        {"slug": "banana", "from": 3, "to": 1, "at": yesterday.isoformat()},
    ])
    got = env.client.get("/api/rank-changes").get_json()
    assert [m["entry_id"] for m in got] == ["cherry", "apple"]


def test_no_moves_file_answers_empty_list(env):
    resp = env.client.get("/api/rank-changes")
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_undo_moves_entry_back_and_pins_it(env):
    resp = env.client.post("/api/rank-changes/undo", json={"entry_id": "banana", "old_rank": 1})
    assert resp.status_code == 200
    assert store.read_order(env.root) == ["banana", "cherry", "apple"]
    pin = pins.load_pins(env.root)["banana"]
    assert pin["position"] == 0 and pin["note"] == "owner undo"
    assert len(env.pushes) == 1


def test_undo_uses_old_index_when_sent(env):
    resp = env.client.post("/api/rank-changes/undo", json={"entry_id": "banana", "old_rank": 1, "old_index": 1})
    assert resp.status_code == 200
    assert store.read_order(env.root) == ["cherry", "banana", "apple"]
    assert pins.load_pins(env.root)["banana"]["position"] == 1


def test_refused_pin_answers_409_and_leaves_order(env):
    pins.add_pin(env.root, "cherry", position=0)
    before = store.read_order(env.root)
    resp = env.client.post("/api/rank-changes/undo", json={"entry_id": "banana", "old_rank": 1})
    assert resp.status_code == 409
    assert "already held by cherry" in resp.get_json()["error"]
    assert store.read_order(env.root) == before
    assert env.pushes == []


def test_unknown_slug_answers_400_and_writes_nothing(env):
    before = store.read_order(env.root)
    resp = env.client.post("/api/rank-changes/undo", json={"entry_id": "nope", "old_rank": 1})
    assert resp.status_code == 400
    assert store.read_order(env.root) == before
    assert pins.load_pins(env.root) == {}
    assert env.pushes == []


@pytest.mark.parametrize("body", [
    [],
    {"old_rank": 3},
    {"entry_id": "banana"},
    {"entry_id": 123, "old_rank": 2},
    {"entry_id": "banana", "old_rank": "abc"},
    {"entry_id": "banana", "old_rank": True},
])
def test_bad_bodies_are_refused(env, body):
    resp = env.client.post("/api/rank-changes/undo", json=body)
    assert resp.status_code == 400
    assert resp.get_json()["status"] == "error"
    assert env.pushes == []


def test_oversized_digit_old_rank_is_a_json_400(env):
    resp = env.client.post("/api/rank-changes/undo", json={"entry_id": "banana", "old_rank": "1" * 5000})
    assert resp.status_code == 400
    assert resp.get_json()["status"] == "error"
    assert env.pushes == []


def test_oversized_digit_old_index_is_a_json_400(env):
    resp = env.client.post("/api/rank-changes/undo", json={"entry_id": "banana", "old_rank": 1, "old_index": "1" * 5000})
    assert resp.status_code == 400
    assert resp.get_json()["status"] == "error"
    assert env.pushes == []
