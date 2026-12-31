"""The once-per-start sync, run AFTER the server is listening. Standard library only.

Until 2026-12-01 server/app.py ran status.sync_all() BEFORE app.run(): with about a hundred features the port stayed closed for minutes (7 minutes
measured on 2026-11-28, 40 to 80 seconds on a good day), the dashboard reported 'did not report healthy within its start window', and a second click
started a second process that synced the same files. Now the caller starts the sync in a background thread and goes straight on to listen.

It is one run per process, started by the start event; there is no timer and no loop. A second Feature Forge started while one is already serving the
port does not sync at all (the first one owns the files). A failure is recorded and logged, never raised: a broken feature must not stop the server.
"""
from __future__ import annotations

import logging
import socket
import threading
import time

_lock = threading.Lock()
_state = {"state": "not started", "startedAt": None, "finishedAt": None, "error": None}


def status() -> dict:
    """{'state': 'not started' | 'running' | 'done' | 'failed' | 'skipped', 'startedAt', 'finishedAt', 'error'} for GET /api/startup-sync."""
    with _lock:
        return dict(_state)


def _set(**kw) -> None:
    with _lock:
        _state.update(kw)


def port_in_use(host: str, port: int, timeout: float = 0.5) -> bool:
    """True when something already accepts connections on host:port (another Feature Forge is serving)."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def start(run, already_serving: bool = False) -> threading.Thread | None:
    """Start `run()` once in a daemon thread and return the thread at once; None when nothing was started.

    Nothing is started when another Feature Forge already serves the port (state 'skipped') or when a run was already started in this process."""
    with _lock:
        if _state["state"] != "not started":
            return None
        if already_serving:
            _state.update(state="skipped", error="another Feature Forge is already serving the port", finishedAt=_now())
            return None
        _state.update(state="running", startedAt=_now())

    def work():
        try:
            run()
        except Exception as e:  # noqa: BLE001 - a broken feature must not crash the server; the failure is recorded and logged
            logging.getLogger("feature-forge").exception("sync_all on startup failed")
            _set(state="failed", error=str(e)[:300], finishedAt=_now())
            return
        _set(state="done", finishedAt=_now())

    thread = threading.Thread(target=work, name="startup-sync", daemon=True)
    thread.start()
    return thread


def _reset_for_tests() -> None:
    _set(state="not started", startedAt=None, finishedAt=None, error=None)
