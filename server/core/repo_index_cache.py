"""TTL cache for the repo index scan.

Standard library only. Expiry is lazy: it is checked on each call, with no
background work of any kind.

SHARED CONTRACT:
  get_repo_index(scan_fn, ttl_ms=30000, now=None)
      `now` is epoch milliseconds (a number), or None for the current time.
  clear_repo_index_cache()

The cache stores (value, expires_at_epoch_ms) tuples in a module-level dict,
guarded by a module-level threading.Lock.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

_CACHE_KEY = "repo_index"
_lock = threading.Lock()
_cache: dict[str, tuple[Any, float]] = {}


def get_repo_index(
    scan_fn: Callable[[], Any],
    ttl_ms: float = 30000,
    now: float | None = None,
) -> Any:
    """Return the cached value while it is fresh, otherwise call scan_fn.

    A failed scan propagates its exception and stores nothing. The lock is
    not held during scan_fn, so a slow scan does not block other callers.
    """
    now_ms = time.time() * 1000.0 if now is None else now

    with _lock:
        entry = _cache.get(_CACHE_KEY)
        if entry is not None and now_ms < entry[1]:
            return entry[0]

    value = scan_fn()

    with _lock:
        _cache[_CACHE_KEY] = (value, now_ms + ttl_ms)
    return value


def clear_repo_index_cache() -> None:
    """Empty the cache so the next get_repo_index call rescans."""
    with _lock:
        _cache.clear()
