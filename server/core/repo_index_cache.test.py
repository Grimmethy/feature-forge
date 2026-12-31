"""Tests for server/core/repo_index_cache.py.

Run with: python3 -I server/core/repo_index_cache.test.py -v
"""
import os
import sys
import unittest

# Isolated mode (-I) drops the script directory from sys.path, so add it
# explicitly so that `repo_index_cache` resolves to the sibling module.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import repo_index_cache as ric  # noqa: E402
from repo_index_cache import get_repo_index, clear_repo_index_cache  # noqa: E402

TTL = 30000
T0 = 1_700_000_000_000  # an epoch-ms instant


class CountingScan:
    def __init__(self):
        self.count = 0

    def __call__(self):
        self.count += 1
        return [{"name": "a", "registered": False}]


class RepoIndexCacheTests(unittest.TestCase):
    def setUp(self):
        clear_repo_index_cache()

    def tearDown(self):
        clear_repo_index_cache()

    def test_repeat_call_within_ttl_does_not_rescan(self):
        scan = CountingScan()
        first = get_repo_index(scan, ttl_ms=TTL, now=T0)
        second = get_repo_index(scan, ttl_ms=TTL, now=T0 + TTL - 1)
        self.assertEqual(scan.count, 1)
        self.assertEqual(first, second)

    def test_call_at_expiry_rescans(self):
        scan = CountingScan()
        get_repo_index(scan, ttl_ms=TTL, now=T0)
        get_repo_index(scan, ttl_ms=TTL, now=T0 + TTL)
        self.assertEqual(scan.count, 2)

    def test_call_after_expiry_returns_new_result(self):
        results = iter([[{"name": "old"}], [{"name": "new"}]])
        scan = lambda: next(results)  # noqa: E731
        self.assertEqual(get_repo_index(scan, ttl_ms=TTL, now=T0), [{"name": "old"}])
        self.assertEqual(
            get_repo_index(scan, ttl_ms=TTL, now=T0 + TTL + 1), [{"name": "new"}]
        )

    def test_clear_forces_rescan(self):
        scan = CountingScan()
        get_repo_index(scan, ttl_ms=TTL, now=T0)
        clear_repo_index_cache()
        get_repo_index(scan, ttl_ms=TTL, now=T0)
        self.assertEqual(scan.count, 2)

    def test_stored_expiry_is_now_plus_ttl(self):
        get_repo_index(CountingScan(), ttl_ms=TTL, now=T0)
        value, expires_at = ric._cache["repo_index"]
        self.assertEqual(expires_at, T0 + TTL)
        self.assertEqual(value, [{"name": "a", "registered": False}])

    def test_failed_scan_propagates_and_is_not_cached(self):
        attempts = [0]

        def failing():
            attempts[0] += 1
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            get_repo_index(failing, ttl_ms=TTL, now=T0)
        self.assertNotIn("repo_index", ric._cache)

        scan = CountingScan()
        result = get_repo_index(scan, ttl_ms=TTL, now=T0)
        self.assertEqual(scan.count, 1)
        self.assertEqual(result, [{"name": "a", "registered": False}])
        self.assertEqual(attempts[0], 1)


if __name__ == "__main__":
    unittest.main()
