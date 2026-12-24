'''Pure helpers for archive rules.

Assumption: done ids look like 'HUB0127-a'. The stem is the part before the first
separator (one of - _ . / :), and prefix_matches compares stems exactly, so
'HUB0127' never matches 'HUB01271-a'.
'''
import re
import subprocess

OWNER_WORDS = ('dropped', 'retired', 'withdrawn', 'satisfied', 'superseded')
DONE_LABEL_PREFIX = 'dropped by the owner: '
_SHA_RE = re.compile(r'\b[0-9a-fA-F]{7,40}\b')
_STEM_SPLIT = re.compile(r'[-_./:]')


def owner_drop(reason):
    '''Return a done label if the reason reads as an owner drop, else None.'''
    lowered = reason.lower()
    if 'owner' in lowered and any(w in lowered for w in OWNER_WORDS):
        return DONE_LABEL_PREFIX + reason
    return None


def sha_candidates(reason):
    '''Return the 7-40 hex tokens in reason, in order, case preserved.'''
    return _SHA_RE.findall(reason)


def is_merged_sha(repo, sha, base, cache):
    '''True only if sha is an ancestor of base in repo (read-only git check).

    Results are cached per run on (repo, sha, base). Any git failure, including
    a missing git binary (OSError), returns False so nothing is closed by error.
    '''
    key = (repo, sha, base)
    if key in cache:
        return cache[key]
    try:
        proc = subprocess.run(
            ['git', '-C', repo, 'merge-base', '--is-ancestor', sha, base],
            capture_output=True, text=True, timeout=20)
        merged = proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        merged = False
    cache[key] = merged
    return merged


def _stem(task_id):
    return _STEM_SPLIT.split(task_id, 1)[0]


def prefix_matches(task_prefix, done_ids):
    '''Return the done ids whose stem equals task_prefix exactly.'''
    return [d for d in done_ids if _stem(d) == task_prefix]
