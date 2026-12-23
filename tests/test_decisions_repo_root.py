"""server/core/decisions.py must resolve the repo itself as its root, not the repo's parent.

The storage tests point _DECISIONS_DIR at a temp dir and stub _entry_exists, so they never saw that the real root
climbed one level too high (lists written to <parent>/decisions/, real slugs refused from <parent>/features/).
These tests never assign _REPO_ROOT or _DECISIONS_DIR and never write anything: they assert on the paths.
"""

from __future__ import annotations

import os
from pathlib import Path

from server.core import decisions, store

EXPECTED_ROOT = Path(__file__).resolve().parent.parent
REAL_SLUG = "decision-fan-out-owner-decisions-reach-filed-entries-without-a-session-clicking-through-each-grill"


def test_anchor_is_the_repo_holding_decisions_py():
    assert (EXPECTED_ROOT / "server" / "core" / "decisions.py").is_file()
    assert Path(decisions.__file__).resolve() == EXPECTED_ROOT / "server" / "core" / "decisions.py"


def test_repo_root_is_the_repo_holding_decisions_py():
    assert Path(decisions._REPO_ROOT).resolve() == EXPECTED_ROOT
    assert Path(decisions.__file__).resolve().parents[2] == Path(decisions._REPO_ROOT).resolve()


def test_decisions_dir_is_inside_the_repo():
    assert Path(decisions._DECISIONS_DIR).resolve() == EXPECTED_ROOT / "decisions"


def test_root_matches_the_store_features_root():
    # The rest of server/core finds entries through store.DEFAULT_ROOT; decisions must look in the same folder.
    assert Path(decisions._REPO_ROOT).resolve() / "features" == store.DEFAULT_ROOT.resolve()


def test_entry_exists_looks_up_the_real_slug_inside_the_repo(monkeypatch):
    # features/ is gitignored runtime data, so a fresh checkout may not hold the folder. Record the path that
    # _entry_exists checks (read-only) and require it to be <repo>/features/<slug>; when the folder is present
    # (the live checkout), the slug must also be found.
    seen = []
    real_isdir = os.path.isdir

    def recording_isdir(path):
        seen.append(path)
        return real_isdir(path)

    monkeypatch.setattr(decisions.os.path, "isdir", recording_isdir)
    found = decisions._entry_exists(REAL_SLUG)
    monkeypatch.undo()

    assert [Path(p).resolve() for p in seen] == [EXPECTED_ROOT / "features" / REAL_SLUG]
    assert found == (EXPECTED_ROOT / "features" / REAL_SLUG).is_dir()
    if (EXPECTED_ROOT / "features" / REAL_SLUG).is_dir():
        assert found is True
