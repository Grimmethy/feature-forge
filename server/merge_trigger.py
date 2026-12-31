"""Runs the check-off sweep once after a merge row lands in a project's push ledger.

Step 1 of 2: this module only. Nothing calls MergeSweepTrigger yet; step 2 wires it
into GET /api/features in server/app.py.

SCHEMA UNVERIFIED: the merge-row marker in _is_merge_row (row["type"] == "merge") is a
fixture assumption. No real queue/main-push-ledger.jsonl was reachable from this repo, so
the marker has not been checked against a writer. Change _is_merge_row only if the real
schema differs.

The trigger holds no thread or timer. Each check stats each ledger, reads only bytes
appended since the last check, and calls sweep_fn at most once per call.
"""

import json
import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

LEDGER_RELPATH = "queue/main-push-ledger.jsonl"
_CHUNK = 64 * 1024


def _is_merge_row(row) -> bool:
    """The only place the merge marker is defined (schema unverified, see module docstring)."""
    return isinstance(row, dict) and row.get("type") == "merge"


def _last_newline_end(path: Path, size: int) -> int:
    """Byte offset just past the last b'\\n' in the first `size` bytes, or 0 if none."""
    with open(path, "rb") as f:
        pos = size
        while pos > 0:
            start = max(0, pos - _CHUNK)
            f.seek(start)
            chunk = f.read(pos - start)
            idx = chunk.rfind(b"\n")
            if idx != -1:
                return start + idx + 1
            pos = start
    return 0


def _scan(path: Path, start: int, end: int, label: str) -> tuple[bool, int]:
    """Parse complete lines in bytes [start, end). Returns (saw_merge, bytes_consumed).

    Consumes only up to the last newline; a trailing partial line is left for the next call.
    Logs counts and line numbers, never row contents.
    """
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read(end - start)
    nl = data.rfind(b"\n")
    if nl == -1:
        return False, 0
    complete = data[: nl + 1]
    merge_seen = False
    bad = []
    for lineno, raw in enumerate(complete.split(b"\n"), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            bad.append(lineno)
            continue
        if _is_merge_row(row):
            merge_seen = True
    if bad:
        logger.warning("%s: skipped %d malformed line(s) at line(s) %s", label, len(bad), bad[:20])
    return merge_seen, len(complete)


class MergeSweepTrigger:
    def __init__(self):
        self._lock = threading.Lock()
        self._stat: dict[str, tuple[int, int]] = {}
        self._offset: dict[str, int] = {}

    def check_and_sweep(self, projects, sweep_fn) -> None:
        fire = False
        with self._lock:
            for project in projects:
                path = Path(project) / LEDGER_RELPATH
                key = str(path)
                try:
                    st = os.stat(path)
                except FileNotFoundError:
                    logger.info("%s missing; skipped", LEDGER_RELPATH)
                    continue
                except OSError:
                    logger.exception("could not stat %s", LEDGER_RELPATH)
                    continue
                pair = (st.st_mtime_ns, st.st_size)
                if key not in self._stat:
                    # First sight is the baseline: old merges are never swept.
                    try:
                        self._offset[key] = _last_newline_end(path, st.st_size)
                    except OSError:
                        logger.exception("could not read %s", LEDGER_RELPATH)
                        continue
                    self._stat[key] = pair
                    continue
                if pair == self._stat[key]:
                    continue
                offset = self._offset.get(key, 0)
                if st.st_size < offset:
                    offset = 0  # truncated or rotated
                try:
                    merge_seen, consumed = _scan(path, offset, st.st_size, LEDGER_RELPATH)
                except OSError:
                    logger.exception("could not read %s", LEDGER_RELPATH)
                    continue
                self._offset[key] = offset + consumed
                self._stat[key] = pair
                fire = fire or merge_seen
        if fire:
            try:
                sweep_fn()
            except Exception:
                logger.exception("merge-triggered sweep failed; POST /api/features/sweep is the recovery")
