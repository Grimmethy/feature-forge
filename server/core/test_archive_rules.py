'''Tests for server.core.archive_rules (unittest; git is mocked, never run).'''
import unittest
from unittest import mock

from server.core import archive_rules as ar

RUN = 'server.core.archive_rules.subprocess.run'


def _proc(returncode):
    return mock.Mock(returncode=returncode)


class TestOwnerDrop(unittest.TestCase):
    def test_protected_case_keeps_full_reason_in_label(self):
        '''Pins the known keyword behavior: a real defect worded as an owner drop still matches.'''
        reason = 'owner dropped TLS 1.0 support; the handshake still fails on legacy clients'
        self.assertEqual(ar.owner_drop(reason), 'dropped by the owner: ' + reason)

    def test_ownership_dropped_matches_substring(self):
        self.assertIsNotNone(ar.owner_drop('ownership dropped'))

    def test_owner_still_active_is_none(self):
        self.assertIsNone(ar.owner_drop('owner is still active'))

    def test_owner_withdrawn_matches(self):
        self.assertIsNotNone(ar.owner_drop('owner withdrawn'))

    def test_withdrawn_alone_is_none(self):
        self.assertIsNone(ar.owner_drop('withdrawn'))


class TestShaCandidates(unittest.TestCase):
    def test_returns_both_tokens(self):
        self.assertEqual(ar.sha_candidates('fixed in 1a2b3c4 and deadbeef0'),
                         ['1a2b3c4', 'deadbeef0'])

    def test_41_hex_run_yields_no_truncated_token(self):
        self.assertEqual(ar.sha_candidates('a' * 41), [])

    def test_no_sha_is_empty(self):
        self.assertEqual(ar.sha_candidates('nothing here'), [])


class TestIsMergedSha(unittest.TestCase):
    def test_ancestor_returns_true_with_read_only_args(self):
        cache = {}
        with mock.patch(RUN, return_value=_proc(0)) as run:
            self.assertTrue(ar.is_merged_sha('/r', 'abc1234', 'master', cache))
        self.assertEqual(run.call_args[0][0],
                         ['git', '-C', '/r', 'merge-base', '--is-ancestor', 'abc1234', 'master'])

    def test_non_ancestor_returns_false(self):
        with mock.patch(RUN, return_value=_proc(1)):
            self.assertFalse(ar.is_merged_sha('/r', 'abc1234', 'master', {}))

    def test_unknown_sha_exit_128_returns_false(self):
        with mock.patch(RUN, return_value=_proc(128)):
            self.assertFalse(ar.is_merged_sha('/r', 'abc1234', 'master', {}))

    def test_oserror_returns_false(self):
        with mock.patch(RUN, side_effect=OSError('no git')):
            self.assertFalse(ar.is_merged_sha('/r', 'abc1234', 'master', {}))

    def test_same_key_hits_cache_not_git(self):
        cache = {}
        with mock.patch(RUN, return_value=_proc(0)) as run:
            ar.is_merged_sha('/r', 'abc1234', 'master', cache)
            ar.is_merged_sha('/r', 'abc1234', 'master', cache)
        self.assertEqual(run.call_count, 1)

    def test_cache_key_includes_repo_and_base(self):
        cache = {}
        with mock.patch(RUN, return_value=_proc(0)) as run:
            ar.is_merged_sha('/r1', 'abc1234', 'master', cache)
            ar.is_merged_sha('/r2', 'abc1234', 'master', cache)
            ar.is_merged_sha('/r1', 'abc1234', 'dev', cache)
        self.assertEqual(run.call_count, 3)


class TestPrefixMatches(unittest.TestCase):
    def test_exact_stem_only(self):
        self.assertEqual(ar.prefix_matches('HUB0127', ['HUB0127-a', 'HUB01271-a']),
                         ['HUB0127-a'])

    def test_no_match_is_empty(self):
        self.assertEqual(ar.prefix_matches('HUB0127', ['HUB9999-a']), [])


class TestNothingClosedByDefault(unittest.TestCase):
    def test_plain_reason_closes_nothing(self):
        reason = 'task was postponed to next quarter'
        self.assertIsNone(ar.owner_drop(reason))
        self.assertEqual(ar.sha_candidates(reason), [])
        with mock.patch(RUN, return_value=_proc(1)):
            self.assertFalse(ar.is_merged_sha('/r', 'abc1234', 'master', {}))
        self.assertEqual(ar.prefix_matches('HUB0127', []), [])


if __name__ == '__main__':
    unittest.main()
