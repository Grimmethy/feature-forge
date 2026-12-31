'''Adopt-or-build decisions the system makes without the owner (step 2 of 5).

classify(row) is pure: no file, no clock. decide_feature(feature_dir) makes one pass over the use/adapt rows of a
feature's prior-art.md. It records a system decision where the rules are clear (adopt-cases.jsonl, decidedBy 'system'),
holds the rest for the CEO (adopt-held.jsonl), and writes one line to adopt-decide-log.jsonl for each decision, skip,
hold and star failure. Nothing here runs by itself: the callers are decide_feature and the --backfill CLI, run by hand.
'''
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

from . import adopt_cases, courtesy_star, prior_art

PERMISSIVE = frozenset({'mit', 'apache-2.0', 'bsd-2-clause', 'bsd-3-clause', 'isc', '0bsd', 'unlicense', 'zlib'})
LEARN_ONLY = frozenset({'gpl-2.0', 'gpl-3.0', 'agpl-3.0', 'lgpl-2.1', 'lgpl-3.0', 'sspl-1.0', 'cc-by-nc-4.0', 'proprietary'})
ALIASES = {
    'apache 2.0': 'apache-2.0',
    'apache 2': 'apache-2.0',
    'apache-2': 'apache-2.0',
    'apache license 2.0': 'apache-2.0',
    'gplv3': 'gpl-3.0',
    'gpl v3': 'gpl-3.0',
    'gpl-3': 'gpl-3.0',
}
LOG = 'adopt-decide-log.jsonl'
COUNT_KEYS = ('decided', 'held', 'skipped', 'starred', 'star_failed')
DUPLICATE = 'duplicate key in one pass'


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def _read_rows(path: Path) -> list:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _append(path: Path, obj: dict) -> None:
    with open(path, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(obj, sort_keys=True) + '\n')


def normalise_licence(text) -> str:
    '''Lowercase, single-spaced, without a trailing license word, then the alias table. '' when none is stated.'''
    if text is None:
        return ''
    t = ' '.join(str(text).strip().lower().split())
    for suffix in (' license', ' licence'):
        if t.endswith(suffix):
            t = t[: -len(suffix)]
    return ALIASES.get(t, t)


def permissive_choice(lic: str) -> str:
    """The licence we may take the project under, or an empty string. A choice (mit or apache-2.0, mit/apache-2.0, the
    usual pair for Rust crates) needs one permissive side; anything with 'and', 'with' or brackets is left for the CEO."""
    if '(' in lic or {'and', 'with'} & set(lic.split()):
        return ''
    for part in lic.replace('/', ' or ').split(' or '):
        part = ALIASES.get(part.strip(), part.strip())
        if part in PERMISSIVE:
            return part
    return ''


def classify(row: dict) -> tuple:
    '''(route, reason) for one prior-art row. Route is adopt, build, ceo or skip. Checks run in this fixed order.'''
    key = adopt_cases._key(row)
    if not key:
        return 'skip', 'no url or name'
    verdict = str(row.get('label') or '').strip().lower()
    if verdict not in ('use', 'adapt'):
        shown = verdict or 'none'
        return 'build', f'verdict {shown}: learn from it, build our own'
    lic = normalise_licence(row.get('license'))
    if not lic:
        return 'build', 'no licence stated: all rights reserved'
    if lic in LEARN_ONLY:
        return 'build', f'{lic} is learn-only'
    allowed = permissive_choice(lic)
    if allowed:
        extra = ': take the parts that fit' if verdict == 'adapt' else ''
        return 'adopt', f'{allowed} is permissive and verdict is {verdict}{extra}'
    return 'ceo', 'unrecognised licence ' + repr(row.get('license'))


def hold(feature_dir, key: str, feature: str, reason: str) -> bool:
    '''Append the key to adopt-held.jsonl unless it is already held. True when a line was written.'''
    fdir = Path(feature_dir)
    if key in adopt_cases._held_keys(fdir):
        return False
    _append(fdir / adopt_cases.HELD, {'key': key, 'feature': feature, 'reason': reason, 'at': _now()})
    return True


def log_event(feature_dir, key: str, kind: str, reason: str) -> bool:
    '''Append one line to adopt-decide-log.jsonl unless the same key, kind and reason is already there.'''
    path = Path(feature_dir) / LOG
    for row in _read_rows(path):
        if row.get('key') == key and row.get('kind') == kind and row.get('reason') == reason:
            return False
    _append(path, {'key': key, 'kind': kind, 'reason': reason, 'at': _now()})
    return True


def star_adopted(feature_dir, row: dict, case: dict) -> dict:
    '''Star the repo once, through courtesy_star. Called only for a newly created adopt case; row is for context only.'''
    return courtesy_star.courtesy_star(feature_dir, case, courtesy_star.default_runner)


def _star(fdir: Path, key: str, row: dict, case: dict, counts: dict) -> None:
    try:
        result = star_adopted(fdir, row, case)
    except Exception as exc:  # noqa: BLE001 - the decision stands; the failure is logged and never retried
        result = {'starError': str(exc)}
    if result.get('starError'):
        counts['star_failed'] += 1
        log_event(fdir, key, 'star-failed', str(result['starError'])[:500])
    elif result.get('starredAt'):
        counts['starred'] += 1


def decide_feature(feature_dir) -> dict:
    '''One pass over the use/adapt rows of one feature. Returns the counts; raises if prior-art.md is unreadable.'''
    fdir = Path(feature_dir)
    counts = {k: 0 for k in COUNT_KEYS}
    loaded = prior_art.load_prior_art(fdir / 'prior-art.md')
    if loaded['state'] == 'error':
        raise ValueError(loaded['error'])
    if loaded['state'] not in ('done', 'nothing-found'):
        return counts
    feature = fdir.name
    answered = adopt_cases.answered_keys(fdir)
    held_keys = adopt_cases._held_keys(fdir)
    seen = set()
    for row in adopt_cases.adopt_results(loaded['parsed']):
        key = adopt_cases._key(row)
        try:
            if not key:
                _, reason = classify(row)
                log_event(fdir, '', 'skipped', reason)
                counts['skipped'] += 1
                continue
            if key in seen:
                hold(fdir, key, feature, DUPLICATE)
                log_event(fdir, key, 'held', DUPLICATE)
                counts['held'] += 1
                continue
            seen.add(key)
            if key in answered:
                if answered[key].get('decidedBy') != 'system':
                    log_event(fdir, key, 'skipped', 'already answered by owner')
                counts['skipped'] += 1
                continue
            if key in held_keys:
                counts['held'] += 1
                continue
            route, reason = classify(row)
            if route == 'skip':
                log_event(fdir, key, 'skipped', reason)
                counts['skipped'] += 1
            elif route == 'ceo':
                hold(fdir, key, feature, reason)
                log_event(fdir, key, 'held', reason)
                counts['held'] += 1
            else:
                case, created = adopt_cases.record_decision(fdir, key, route, reason, decided_by='system')
                log_event(fdir, key, 'decided', reason)
                counts['decided'] += 1
                # an adapt result is only starred once parts of it are really used
                if route == 'adopt' and created and str(row.get('label')).strip().lower() == 'use':
                    _star(fdir, key, row, case, counts)
        except Exception as exc:  # noqa: BLE001 - one bad row must not stop the pass
            log_event(fdir, key or '?', 'error', repr(exc)[:500])
    return counts


def feature_dirs(root) -> list:
    base = Path(root)
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and (p / 'prior-art.md').is_file())


def run_backfill(dirs) -> dict:
    '''decide_feature for each directory, each in its own try. A failing feature is reported and the rest still run.'''
    features, failed = {}, 0
    for fdir in dirs:
        name = Path(fdir).name
        try:
            features[name] = decide_feature(fdir)
        except Exception as exc:  # noqa: BLE001 - one broken feature must not stop the others
            failed += 1
            features[name] = {'failed': str(exc)}
            print(f'feature {fdir} failed: {exc}', file=sys.stderr)
    return {'features': features, 'failed': failed}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='python -m server.core.adopt_decide')
    ap.add_argument('--backfill', action='store_true', help='decide every feature under --root once')
    ap.add_argument('--root', default='features', help='features directory: one subfolder per feature')
    args = ap.parse_args(argv)
    if not args.backfill:
        ap.error('nothing to do: pass --backfill')
    summary = run_backfill(feature_dirs(args.root))
    print(json.dumps(summary, sort_keys=True))
    return 1 if summary['failed'] else 0


if __name__ == '__main__':
    sys.exit(main())
