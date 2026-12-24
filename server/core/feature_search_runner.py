"""Start the prior-art search for a feature from Feature Forge (prior-art entry FF-4, "Search now").

It runs the SAME command the overseer uses (agent-manager-pipeline-ops src/overseer-prior-art.js), in the agent-manager checkout with
agent-manager.env loaded, `node scripts/feature-search.js <slug>`, and keeps the run in the same files so each sees the other's runs:
  <state dir>/<slug>.pid   the pid that was started
  <state dir>/<slug>.exit  the exit code the run wrote at its end
  <state dir>/<slug>.log   its output (appended)
  <state dir>/<slug>.sha   the hash of src/search/ the run started under
  state dir = $HOME/.local/state/agent-manager/prior-art-search; checkout = $AGENT_MANAGER_CORE_REPO_ROOT.
One run per slug. "Search all filtered" runs its features one after another (the next starts when the one before ends), so many
searches never hit the search sources at once. That queue lives in this process: a server restart drops what had not started
(a run already started goes on and is seen again through its files).

Events only, no polling: a change (start, end, queue) wakes whoever waits in next_snapshot(). The end of a run is learned from the
process itself (Popen.wait for our own child, a pidfd for a run someone else started).
"""
from __future__ import annotations

import hashlib
import os
import select
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from . import prior_art, store

CORE_DEFAULT = "/media/model-cache/github/agent-manager"
ENV_FILE = "agent-manager.env"
SCRIPT_NAME = "scripts/feature-search.js"
# Word for word the overseer's: $1 = agent-manager checkout, $2 = slug, $3 = exit file.
SCRIPT = 'cd "$1" && set -a && . ./agent-manager.env && set +a && node scripts/feature-search.js "$2"; echo $? > "$3"'
MARK = "feature-search"
LIVE = ("queued", "running")


class SearchRefused(RuntimeError):
    """A search that was not started. The message says why; code is the HTTP status."""

    def __init__(self, message: str, code: int = 409):
        super().__init__(message)
        self.code = code


def core_root() -> str:
    return (os.environ.get("AGENT_MANAGER_CORE_REPO_ROOT") or "").strip() or CORE_DEFAULT


def default_state_dir() -> Path:
    return Path(os.environ.get("HOME") or os.path.expanduser("~")) / ".local" / "state" / "agent-manager" / "prior-art-search"


def search_code_hash(core: str) -> str:
    """The same value as the overseer's searchCodeHash: every file under src/search/. 'none' when there is none."""
    root = os.path.join(core, "src", "search")
    files = sorted(os.path.join(d, n) for d, _, names in os.walk(root) for n in names if os.path.isfile(os.path.join(d, n)))
    if not files:
        return "none"
    h = hashlib.sha256()
    for f in files:
        h.update(os.path.relpath(f, root).encode() + b"\0")
        h.update(Path(f).read_bytes() + b"\0")
    return h.hexdigest()[:16]


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _is_search_process(pid: int, slug: str) -> bool:
    """Whether pid is still a search for this slug (a pid can be reused after a reboot). Reads /proc; sends no signal."""
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return MARK.encode() in args and slug.encode() in args


def _in_test_run() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules or sys.argv[0].endswith("unittest")


class Runner:
    def __init__(self, features_root: Path | None = None, state_dir: Path | None = None, core: str | None = None):
        self.features_root = Path(features_root) if features_root is not None else store.DEFAULT_ROOT
        self.state_dir = Path(state_dir) if state_dir is not None else default_state_dir()
        self.core = core or core_root()
        self._cond = threading.Condition(threading.RLock())
        self._version = 0
        self._watched: set[tuple[str, int]] = set()
        self._queue: deque[str] = deque()
        self._current: tuple[str, int] | None = None     # the batch run that is going
        self._total = 0
        self._finished = 0
        self._failed: list[dict] = []

    # -- one feature -------------------------------------------------------------------------------------------------------------
    def _file(self, slug: str, ext: str) -> Path:
        return self.state_dir / f"{slug}.{ext}"

    def status(self, slug: str) -> dict:
        """{slug, state: idle|queued|running|done|failed, message}."""
        with self._cond:
            if slug in self._queue:
                return self._row(slug, "queued", "Search queued: it starts when the one before it ends.")
            raw = _read(self._file(slug, "pid"))
            if not raw or not raw.isdigit() or int(raw) <= 1:
                return self._row(slug, "idle", "")
            pid = int(raw)
            code = _read(self._file(slug, "exit"))
            if not code:
                if _is_search_process(pid, slug):
                    self._watch(slug, pid, None)
                    return self._row(slug, "running", "Search running.")
                code = _read(self._file(slug, "exit"))        # it may have ended between the two reads
            log = self._file(slug, "log")
            if not code:
                return self._row(slug, "failed", f"The last search run stopped without an exit code. Log: {log}")
            if code != "0":
                lines = [ln for ln in (_read(log) or "").splitlines() if ln.startswith(("feature-search:", "feature folder"))]
                why = f" {lines[-1][:300]}" if lines else ""
                return self._row(slug, "failed", f"The last search run failed (exit {code}).{why} Log: {log}")
            if prior_art.load_prior_art(self.features_root / slug / "prior-art.md")["state"] == "failed":
                return self._row(slug, "failed", "The search finished with status failed: press Search now to retry.")
            return self._row(slug, "done", "Search done.")

    @staticmethod
    def _row(slug: str, state: str, message: str) -> dict:
        return {"slug": slug, "state": state, "message": message}

    def start(self, slug: str) -> dict:
        with self._cond:
            self._refuse_if_live(slug)
            self._spawn(slug)
            self._changed()
            return self.status(slug)

    def _refuse_if_live(self, slug: str) -> None:
        state = self.status(slug)["state"]
        if state == "running":
            raise SearchRefused("A search for this feature is already running. Wait for it to finish.")
        if state == "queued":
            raise SearchRefused("A search for this feature is already queued. It starts when the one before it ends.")

    def _spawn(self, slug: str) -> int:
        core = Path(self.core)
        for need in (SCRIPT_NAME, ENV_FILE):
            if not (core / need).is_file():
                raise SearchRefused(f"The search runner is missing: {core / need}", 503)
        if _in_test_run() and os.path.realpath(self.core) == os.path.realpath(CORE_DEFAULT):
            raise SearchRefused("The real search is never started inside a test run.", 503)
        exit_file = self._file(slug, "exit")
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            exit_file.unlink(missing_ok=True)
            # FEATURE_SEARCH_FEATURES_ROOT: the search writes into the folder this server reads
            env = {**os.environ, "FEATURE_SEARCH_FEATURES_ROOT": str(self.features_root)}
            with open(self._file(slug, "log"), "ab") as log:
                proc = subprocess.Popen(["bash", "-c", SCRIPT, MARK, self.core, slug, str(exit_file)], stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=log, env=env, start_new_session=True)
        except OSError as e:
            raise SearchRefused(f"The search could not be started: {e}", 502) from e
        # watched before the files are written: whatever happens to them, the child is waited for
        self._watch(slug, proc.pid, proc)
        try:
            self._file(slug, "pid").write_text(f"{proc.pid}\n", encoding="utf-8")
            self._file(slug, "sha").write_text(f"{search_code_hash(self.core)}\n", encoding="utf-8")
        except OSError as e:
            raise SearchRefused(f"The search started but its run files could not be written: {e}", 502) from e
        return proc.pid

    # -- many features, one after another -----------------------------------------------------------------------------------------
    def start_all(self, slugs: list[str]) -> dict:
        with self._cond:
            if self._current is None and not self._queue:
                self._total, self._finished, self._failed = 0, 0, []
            queued, refused = [], []
            for slug in slugs:
                try:
                    self._refuse_if_live(slug)
                except SearchRefused as e:
                    refused.append({"slug": slug, "reason": str(e)})
                    continue
                self._queue.append(slug)
                queued.append(slug)
                self._total += 1
            if self._current is None:
                self._next()
            self._changed()
            return {"queued": queued, "refused": refused}

    def _next(self) -> None:
        """Start the next queued feature. One that cannot start is recorded and the one after it is tried."""
        while self._queue:
            slug = self._queue.popleft()
            try:
                if self.status(slug)["state"] == "running":       # started since it was queued (Search now, the overseer)
                    self._current = (slug, int(_read(self._file(slug, "pid"))))
                else:
                    self._current = (slug, self._spawn(slug))
                return
            except SearchRefused as e:
                self._finished += 1
                self._failed.append({"slug": slug, "reason": str(e)})
        self._current = None

    # -- events -------------------------------------------------------------------------------------------------------------------
    def _watch(self, slug: str, pid: int, proc: subprocess.Popen | None) -> None:
        if (slug, pid) in self._watched:
            return
        self._watched.add((slug, pid))
        threading.Thread(target=self._wait_end, args=(slug, pid, proc), name=f"search-{slug}", daemon=True).start()

    def _wait_end(self, slug: str, pid: int, proc: subprocess.Popen | None) -> None:
        if proc is not None:
            proc.wait()
        else:
            try:
                fd = os.pidfd_open(pid)
            except ProcessLookupError:
                fd = None
            if fd is not None:
                try:
                    select.select([fd], [], [])
                finally:
                    os.close(fd)
        with self._cond:
            self._watched.discard((slug, pid))
            if self._current == (slug, pid):
                self._finished += 1
                end = self.status(slug)
                if end["state"] == "failed":      # a new run of the same feature may already be going: that is not a failure
                    self._failed.append({"slug": slug, "reason": end["message"]})
                self._next()
            self._changed()

    def _changed(self) -> None:
        self._version += 1
        self._cond.notify_all()

    def snapshot(self, slug: str | None = None) -> dict:
        """{batch: {running, queued, total, finished, failed}, feature: status | None, end: nothing left to wait for}."""
        with self._cond:
            batch = {"running": self._current[0] if self._current else None, "queued": len(self._queue), "total": self._total,
                     "finished": self._finished, "failed": list(self._failed)}
            feature = self.status(slug) if slug else None
            busy = self._current is not None or bool(self._queue) or bool(feature and feature["state"] in LIVE)
            return {"batch": batch, "feature": feature, "end": not busy}

    def next_snapshot(self, slug: str | None, seen: int, timeout: float | None = None) -> tuple[int, dict]:
        """Block until something changed after version `seen` (-1: answer at once). timeout is for tests only."""
        with self._cond:
            self._cond.wait_for(lambda: self._version > seen, timeout)
            return self._version, self.snapshot(slug)
