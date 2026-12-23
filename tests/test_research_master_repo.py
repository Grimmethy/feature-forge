"""Tests for the required master_repo field of Research entries (FF-1/1b).

store.validate_master_repo / store.create_feature(kind='research', master_repo=...) must reject a missing, nonexistent,
escaping or repos.yaml-less master repo and accept one with repos.yaml; grill.master_repo_candidates and
GET /api/research/master-repos list only repos with repos.yaml, each with name and path. Every repo lives under tmp_path:
the repos root is redirected through FEATUREFORGE_REPOS_ROOT, so no test reads the real repos.

Run with the repo's venv: .venv/bin/python -m pytest tests/test_research_master_repo.py -v
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import grill, store  # noqa: E402


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """A temp repos root: 'master' has repos.yaml, 'plain' does not, 'master-manual' is a scratch copy with repos.yaml."""
    root = tmp_path / "repos"
    root.mkdir()
    (root / "master").mkdir()
    (root / "master" / "repos.yaml").write_text("repos: []\n", encoding="utf-8")
    (root / "plain").mkdir()
    (root / "master-manual").mkdir()
    (root / "master-manual" / "repos.yaml").write_text("repos: []\n", encoding="utf-8")
    (root / "dir-yaml").mkdir()
    (root / "dir-yaml" / "repos.yaml").mkdir()          # a folder named repos.yaml is not a repos.yaml file
    monkeypatch.setenv("FEATUREFORGE_REPOS_ROOT", str(root))
    return root


@pytest.fixture
def features(tmp_path):
    d = tmp_path / "features"
    d.mkdir()
    return d


def _research(features, master_repo):
    return store.create_feature("Research: Monocle", "find a phone", root=features, kind="research", master_repo=master_repo)


def test_rejects_missing_master_repo(repos, features):
    with pytest.raises(ValueError, match="master_repo is required"):
        _research(features, None)
    with pytest.raises(ValueError, match="master_repo is required"):
        _research(features, "   ")
    assert list(features.iterdir()) == []


def test_rejects_nonexistent_repo(repos, features):
    with pytest.raises(ValueError, match="not found"):
        _research(features, "ghost")
    assert list(features.iterdir()) == []


def test_rejects_repo_without_repos_yaml(repos, features):
    with pytest.raises(ValueError, match="has no repos.yaml"):
        _research(features, "plain")
    with pytest.raises(ValueError, match="has no repos.yaml"):
        _research(features, "dir-yaml")
    assert list(features.iterdir()) == []


def test_rejects_path_traversal(repos, features):
    for bad in ("../x", "..", "master/sub", str(repos / "master")):
        with pytest.raises(ValueError, match="under the repos root"):
            _research(features, bad)
    assert list(features.iterdir()) == []


def test_accepts_repo_with_repos_yaml(repos, features):
    assert store.validate_master_repo(" master ") == "master"
    slug = _research(features, "master")
    text = (features / slug / "request.md").read_text(encoding="utf-8")
    assert "kind: research" in text
    assert "master_repo: master\n" in text          # the name, never the absolute path
    assert str(repos) not in text


def test_explicit_repos_argument_overrides_env(tmp_path, features, monkeypatch):
    monkeypatch.setenv("FEATUREFORGE_REPOS_ROOT", str(tmp_path / "nowhere"))
    other = tmp_path / "other"
    (other / "hub").mkdir(parents=True)
    (other / "hub" / "repos.yaml").write_text("", encoding="utf-8")
    assert store.validate_master_repo("hub", other) == "hub"


def test_non_research_kind_needs_no_master_repo(repos, features):
    slug = store.create_feature("Plain Feature", "do it", root=features)
    text = (features / slug / "request.md").read_text(encoding="utf-8")
    assert "kind: feature" in text
    assert "master_repo" not in text


def test_candidates_list_only_repos_with_repos_yaml(repos):
    assert grill.master_repo_candidates() == [{"name": "master", "path": str(repos / "master")}]


def test_candidates_empty_when_root_missing(tmp_path):
    assert grill.master_repo_candidates(tmp_path / "absent") == []


def test_grill_seed_section_asks_for_master_repo(repos, tmp_path):
    feats = tmp_path / "f2"
    feats.mkdir()
    slug = "research-x"
    (feats / slug).mkdir()
    (feats / slug / "request.md").write_text("# Research: X\nkind: research\n\nbody\n", encoding="utf-8")
    section = grill.master_repo_section(slug, feats, repos)
    assert "REQUIRED" in section and "`master`" in section and str(repos / "master") in section
    assert "plain" not in section
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "No repo under" in grill.master_repo_section(slug, feats, empty)


def test_master_repos_route(repos, features):
    flask_app = pytest.importorskip("server.app")
    client = flask_app.create_app(features).test_client()
    resp = client.get("/api/research/master-repos")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["root"] == str(repos)
    assert data["repos"] == [{"name": "master", "path": str(repos / "master")}]


def test_create_route_validates_master_repo(repos, features):
    flask_app = pytest.importorskip("server.app")
    client = flask_app.create_app(features).test_client()
    bad = client.post("/api/features", json={"title": "Research: A", "request": "r", "kind": "research", "master_repo": "plain"})
    assert bad.status_code == 400 and "repos.yaml" in bad.get_json()["error"]
    ok = client.post("/api/features", json={"title": "Research: A", "request": "r", "kind": "research", "master_repo": "master"})
    assert ok.status_code == 201
