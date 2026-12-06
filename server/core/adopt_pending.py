"""features/<slug>/adopt-pending: the marker that a feature waits on the owner's adopt-or-build answers.

Contract (prior-art entry): Feature Forge writes the file while any use/adapt result of the feature's prior-art search has no
recorded answer, and removes it when every such result is answered. One question per line. No I/O beyond this one file.
"""
from pathlib import Path

NAME = "adopt-pending"


def path_for(feature_dir) -> Path:
    return Path(feature_dir) / NAME


def adopt_question(result: dict) -> str:
    """The Grill's adopt-or-build question for one use/adapt result."""
    return f"Adopt or build `{result.get('name', '')}`?"


def mark_pending(feature_dir, questions) -> bool:
    """Write the marker with one question per line. Nothing to ask -> the marker is removed. Returns True when written."""
    qs = [q for q in questions if q and q.strip()]
    if not qs:
        clear_pending(feature_dir)
        return False
    path_for(feature_dir).write_text("\n".join(qs) + "\n", encoding="utf-8")
    return True


def clear_pending(feature_dir) -> bool:
    """Remove the marker. Returns True when a file was removed."""
    p = path_for(feature_dir)
    if p.is_file():
        p.unlink()
        return True
    return False


def is_pending(feature_dir) -> bool:
    return path_for(feature_dir).is_file()
