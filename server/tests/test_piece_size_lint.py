import os
from pathlib import Path

from server.core.piece_size_lint import NOT_CHECKED, lint_sizes

AM_CORE = Path(os.environ.get("FEATUREFORGE_AM_CORE", "/media/model-cache/github/agent-manager"))


def test_multi_file_and_large_file_warn_and_one_small_file_does_not(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "big.py").write_text("x = 1\n" * 600)
    rows = [
        {"title": "Change three files", "body": "Edit src/a.js, src/b.js and src/c.js", "repoRoot": str(tmp_path)},
        {"title": "Fix one", "body": "Edit src/a.js and src/a.test.js", "repoRoot": str(tmp_path)},
        {"title": "Fix the big one", "body": "Edit src/big.py", "repoRoot": str(tmp_path)},
    ]
    multi, small, big = lint_sizes(rows, AM_CORE)
    assert any(w.startswith("size: spans several files") for w in multi)
    assert small == []
    assert big == ["size: large: src/big.py: 600 lines"]


def test_unreadable_classifier_says_size_not_checked(tmp_path):
    assert lint_sizes([{"title": "t", "body": "b", "repoRoot": str(tmp_path)}], tmp_path) == [[NOT_CHECKED]]
    assert lint_sizes([], tmp_path) == []


def test_wording_alone_with_no_named_file_does_not_warn(tmp_path):
    rows = [{"title": "Check every item", "body": "Do it every 5 minutes", "repoRoot": str(tmp_path)}]
    assert lint_sizes(rows, AM_CORE) == [[]]
