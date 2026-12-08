import json

import pytest

from server.core import store

ROWS = [
    {"slug": "a", "status": "Planned"},
    {"slug": "b", "status": "Done"},
    {"slug": "c", "status": "Planned"},
    {"slug": "d", "status": "Planned"},
]


@pytest.fixture
def root(tmp_path, monkeypatch):
    # list_features reads feature folders; stub it so the order logic is tested alone.
    monkeypatch.setattr(store, "list_features", lambda root=None: ROWS)
    return tmp_path


def saved(root):
    return store.read_order(root)


def test_rank_next_appends_after_last_placed(root):
    store.write_order(root, ["a", "b", "c"])
    result = store.apply_order_action("rank_next", "d", root)
    assert result == ["a", "b", "c", "d"]
    assert store.placed_ranks(root)["d"] == 3


def test_rank_next_skips_done_when_finding_last_placed(root):
    store.write_order(root, ["a", "b"])
    store.apply_order_action("rank_next", "c", root)
    placed = [s for s in saved(root) if s in store.placed_ranks(root)]
    assert placed == ["a", "c"]


@pytest.mark.parametrize("action", ["rank_next", "up", "down", "unrank"])
def test_done_feature_is_rejected_and_nothing_saved(root, action):
    store.write_order(root, ["a", "b", "c"])
    path = root / store.ORDER_FILE
    before = path.read_bytes()
    with pytest.raises(store.StoreError, match="b is Done and is not ranked"):
        store.apply_order_action(action, "b", root)
    assert path.read_bytes() == before


def test_bogus_action_is_refused(root):
    store.write_order(root, ["a"])
    with pytest.raises(store.StoreError):
        store.apply_order_action("bogus", "a", root)
    assert saved(root) == ["a"]


def test_up_swaps_with_placed_neighbour_only(root):
    store.write_order(root, ["a", "b", "c", "d"])
    result = store.apply_order_action("up", "d", root)
    assert result == ["a", "b", "d", "c"]
    assert saved(root) == ["a", "b", "d", "c"]


def test_down_swaps_with_placed_neighbour_only(root):
    store.write_order(root, ["a", "b", "c", "d"])
    result = store.apply_order_action("down", "a", root)
    assert result == ["c", "b", "a", "d"]
    assert saved(root) == ["c", "b", "a", "d"]


def test_unrank_removes_feature_from_order(root):
    store.write_order(root, ["a", "b", "c", "d"])
    result = store.apply_order_action("unrank", "c", root)
    assert result == ["a", "b", "d"]
    assert saved(root) == ["a", "b", "d"]


def test_unknown_feature_is_refused(root):
    store.write_order(root, ["a"])
    with pytest.raises(store.StoreError, match="no such feature"):
        store.apply_order_action("rank_next", "zzz", root)
    assert saved(root) == ["a"]
