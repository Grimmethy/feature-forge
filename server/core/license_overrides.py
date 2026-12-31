"""License override store for feature prior-art results.

Each feature has an optional ``license-overrides.json`` under
``features/<slug>/``.  Each key is a result URL; the value is the override
record::

    {
        "<url>": {
            "label": "allow-use" | "allow-adapt" | "learn",
            "at": "ISO-8601 timestamp",
            "reason": "short text"
        }
    }

The Grill and the Proposals list read this file to decide whether a result's
default label (learn for GPL/AGPL/no-license) should be replaced.

All I/O goes through :func:`read_overrides` and :func:`write_override`; no
other module should open the JSON directly.
"""

import datetime
import json
import os
import tempfile
from pathlib import Path

VALID_LABELS = {"allow-use", "allow-adapt", "learn"}


def overrides_path(feature_dir: str | Path) -> Path:
    """Return the absolute path to the overrides JSON for a feature."""
    return Path(feature_dir) / "license-overrides.json"


def read_overrides(feature_dir: str | Path) -> dict:
    """Return the override mapping for *feature_dir*, or ``{}`` if missing/bad.

    Returns ``{}`` (never raises) when:
    - the file does not exist,
    - the file is not valid JSON,
    - the top-level value is not a dict,
    - a row is missing required keys or has an invalid label.
    """
    path = overrides_path(feature_dir)
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    clean: dict = {}
    for url, row in data.items():
        if not isinstance(row, dict):
            continue
        if "label" not in row or "at" not in row or "reason" not in row:
            continue
        if row["label"] not in VALID_LABELS:
            continue
        clean[url] = {
            "label": row["label"],
            "at": row["at"],
            "reason": row["reason"],
        }
    return clean


def _read_existing_for_write(feature_dir: str | Path) -> dict:
    """Return the raw override mapping that a write must preserve.

    Unlike read_overrides, a file that exists but cannot be parsed, or whose top level is not a dict, raises ValueError instead of being treated as empty. Writing back an empty view would silently discard every other owner override, so the caller must stop and leave the file alone.
    """
    path = overrides_path(feature_dir)
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except ValueError as exc:
        raise ValueError(f"refusing to overwrite unparseable overrides file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"refusing to overwrite overrides file {path}: top level is not an object")
    return data


def write_override(
    feature_dir: str | Path,
    url: str,
    label: str,
    reason: str,
    at: str | None = None,
) -> None:
    """Add or replace the override row for *url*.

    Raises ``ValueError`` for invalid input; never touches the file before
    validation passes.  On success the file is written atomically
    (tempfile + ``os.replace``).
    """
    if not url or not isinstance(url, str) or not url.strip():
        raise ValueError("url must be a non-empty string")
    url = url.strip()
    if label not in VALID_LABELS:
        raise ValueError(
            f"label must be one of {sorted(VALID_LABELS)!r}; got {label!r}"
        )
    if not reason or not isinstance(reason, str) or not reason.strip():
        raise ValueError("reason must be a non-empty string")
    if at is None:
        at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if not isinstance(at, str) or not at.strip():
        raise ValueError("at must be a non-empty ISO-8601 string")

    data = _read_existing_for_write(feature_dir)
    data[url] = {"label": label, "at": at, "reason": reason.strip()}

    feature = Path(feature_dir)
    feature.mkdir(parents=True, exist_ok=True)
    target = overrides_path(feature)

    fd, tmp_path = tempfile.mkstemp(
        prefix=".license-overrides.", suffix=".tmp", dir=str(feature)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_path, target)
    except BaseException:
        # Best-effort cleanup so a failed write does not leave a stray tmp.
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def remove_override(feature_dir: str | Path, url: str) -> None:
    """Remove the override row for *url*.  No-op if absent.

    Deletes the JSON file when the last row is removed.
    """
    if not url or not isinstance(url, str) or not url.strip():
        return
    url = url.strip()
    data = read_overrides(feature_dir)
    if url not in data:
        return
    del data[url]
    if not data:
        target = overrides_path(feature_dir)
        try:
            target.unlink()
        except FileNotFoundError:
            pass
        return
    feature = Path(feature_dir)
    feature.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=".license-overrides.", suffix=".tmp", dir=str(feature)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_path, overrides_path(feature))
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


__all__ = [
    "VALID_LABELS",
    "read_overrides",
    "write_override",
    "remove_override",
    "overrides_path",
]
