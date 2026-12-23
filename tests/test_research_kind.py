"""Tests for the 'research' entry kind in server/core/store.py.

Verifies that create_feature accepts kind='research', writes a kind: line
into request.md, defaults to 'feature' when no kind is given, and rejects
unknown kinds before any folder is created.
"""
import pytest
from pathlib import Path

from server.core import store


def test_research_kind_is_written(tmp_path):
    """A research entry is created and its request.md carries kind: research and the Research: heading.
    A research entry must name a master repo with repos.yaml (FF-1/1b), so a temp one is made outside the features root."""
    repos = tmp_path.parent / (tmp_path.name + "-repos")
    (repos / "hub").mkdir(parents=True)
    (repos / "hub" / "repos.yaml").write_text("repos: []\n", encoding="utf-8")
    slug = store.create_feature(
        "Research: Monocle Phone",
        "We are looking for a replacement phone.",
        root=tmp_path,
        kind="research",
        master_repo="hub",
        repos=repos,
    )
    assert slug == "research-monocle-phone"
    req = tmp_path / slug / "request.md"
    assert req.is_file()
    text = req.read_text(encoding="utf-8")
    assert text.startswith("# Research: Monocle Phone\n")
    assert "kind: research" in text
    assert "We are looking for a replacement phone." in text


def test_default_kind_is_feature(tmp_path):
    """No kind argument -> kind: feature in request.md."""
    slug = store.create_feature("A Feature", "do the thing", root=tmp_path)
    assert slug == "a-feature"
    text = (tmp_path / slug / "request.md").read_text(encoding="utf-8")
    assert "kind: feature" in text


def test_unknown_kind_is_rejected_before_any_folder(tmp_path):
    """An unknown kind raises ValueError and leaves the root empty."""
    with pytest.raises(ValueError, match="unknown kind"):
        store.create_feature(
            "Weird One", "nothing", root=tmp_path, kind="bogus"
        )
    assert list(tmp_path.iterdir()) == []
