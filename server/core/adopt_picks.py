'''The adopt picks of one feature (FF-7): at most three picks for each item, kept in features/<slug>/adopt-picks.jsonl.

One JSON object per line, appended and never rewritten:
  {"kind": "pick", "item", "name", "url", "commit", "license", "take", "files", "why", "pickedBy", "pickedAt"}
  {"kind": "none", "item", "reason", "at"}   <- the item was looked at and nothing fits
This module is the only writer of that file. A broken line is skipped and counted on read, never removed.
Run by hand on one feature folder: python -m server.core.adopt_picks candidates|record|none|list <feature_dir> ...
'''
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

from . import adopt_cases

PICKS = 'adopt-picks.jsonl'
MAX_PICKS_PER_ITEM = 3


class PickError(ValueError):
    '''A refused pick or none record; the message is the reason, shown to the person at the terminal.'''


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def _norm_url(url) -> str:
    '''Address without scheme, trailing slash or .git, lowercased: the same project has the same address.'''
    u = str(url or '').strip().lower()
    for scheme in ('https://', 'http://'):
        if u.startswith(scheme):
            u = u[len(scheme):]
    if u.endswith('.git'):
        u = u[:-4]
    return u.rstrip('/')


def _repo_segment(url) -> str:
    '''The repo name of an address like github.com/owner/repo; '' when the address has no owner and repo.'''
    parts = [p for p in _norm_url(url).split('/') if p]
    return parts[-1] if len(parts) >= 3 else ''


def _append(feature_dir, obj: dict) -> None:
    with open(Path(feature_dir) / PICKS, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(obj, sort_keys=True) + '\n')


def read_records(feature_dir) -> tuple:
    '''(records, report). report = {'skipped': broken lines skipped, 'error': None or the reason the file cannot be read}.
    An unreadable file gives no records and an error; nothing is raised.'''
    path = Path(feature_dir) / PICKS
    report = {'skipped': 0, 'error': None}
    if not path.exists():
        return [], report
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, ValueError) as exc:
        report['error'] = f'cannot read {PICKS}: {exc}'
        return [], report
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            report['skipped'] += 1
            continue
        if isinstance(row, dict) and row.get('kind') in ('pick', 'none'):
            rows.append(row)
        else:
            report['skipped'] += 1
    return rows, report


def picks_for(feature_dir, item) -> tuple:
    '''(records for this item, report). Picks and none records both come back; read them by their kind.'''
    rows, report = read_records(feature_dir)
    return [r for r in rows if r.get('item') == item], report


def adopted_cases(feature_dir) -> dict:
    '''{normalised address: case} for each result this feature adopted (first answer per address wins).'''
    out = {}
    for case in adopt_cases.read_cases(feature_dir):
        if case.get('answer') != 'adopt':
            continue
        out.setdefault(_norm_url(case.get('url') or case.get('name')), case)
    return out


def candidates(feature_dir, own_repos=()) -> list:
    '''Each adopted result with excluded (bool) and reason (text or None). Code rules out: one of our own registered repos,
    an address already seen earlier, and a fork (its reason says fork) of a result already kept. Stars never exclude.'''
    own = {str(n).strip().lower() for n in own_repos}
    seen_urls = set()
    kept_repos = {}
    out = []
    for case in adopt_cases.read_cases(feature_dir):
        if case.get('answer') != 'adopt':
            continue
        url = case.get('url') or ''
        name = case.get('name') or ''
        seg = _repo_segment(url) or name.lower()
        addr = _norm_url(url or name)
        reason = None
        if name.lower() in own or seg in own:
            reason = 'one of our own registered repos'
        elif addr in seen_urls:
            reason = 'same address as an earlier result'
        elif 'fork' in str(case.get('reason') or '').lower() and seg in kept_repos:
            reason = f'a fork of {kept_repos[seg]}'
        seen_urls.add(addr)
        if reason is None and seg:
            kept_repos.setdefault(seg, name or url)
        out.append({
            'name': name, 'url': url, 'license': case.get('license'), 'label': case.get('label'),
            'stars': case.get('stars'), 'last_commit': case.get('last_commit'),
            'excluded': reason is not None, 'reason': reason,
        })
    return out


def record_pick(feature_dir, item, fields: dict, picked_by: str, picked_at: str | None = None) -> dict:
    '''Append one pick. Refuses: no item, no picked_by, no url, a project not adopted in this feature, an empty take or files,
    and a fourth pick for the item. An unreadable picks file also refuses, since the count cannot be made.'''
    item = str(item or '').strip()
    if not item:
        raise PickError('a pick needs an item')
    picked_by = str(picked_by or '').strip()
    if not picked_by:
        raise PickError('a pick needs pickedBy (who picked it)')
    url = str(fields.get('url') or '').strip()
    if not url:
        raise PickError('a pick needs a url')
    take = str(fields.get('take') or '').strip()
    if not take:
        raise PickError('a pick needs a take (what to use, one sentence)')
    files = fields.get('files') or []
    if isinstance(files, str):
        files = files.split(',')
    files = [str(f).strip() for f in files if str(f).strip()]
    if not files:
        raise PickError('a pick needs files (paths in that project)')
    case = adopted_cases(feature_dir).get(_norm_url(url))
    if case is None:
        raise PickError(f'{url} is not an adopted result of this feature')
    rows, report = read_records(feature_dir)
    if report['error']:
        raise PickError(report['error'])
    count = sum(1 for r in rows if r.get('kind') == 'pick' and r.get('item') == item)
    if count >= MAX_PICKS_PER_ITEM:
        raise PickError(f'{item} already has {count} picks; at most {MAX_PICKS_PER_ITEM} per item')
    rec = {
        'kind': 'pick', 'item': item,
        'name': str(fields.get('name') or case.get('name') or '').strip(),
        'url': case.get('url') or url,
        'commit': str(fields.get('commit') or '').strip(),
        'license': str(fields.get('license') or case.get('license') or '').strip(),
        'take': take, 'files': files,
        'why': str(fields.get('why') or '').strip(),
        'pickedBy': picked_by, 'pickedAt': picked_at or _now(),
    }
    _append(feature_dir, rec)
    return rec


def record_none(feature_dir, item, reason: str, at: str | None = None) -> dict:
    '''Append that an item was looked at and nothing fits, with the reason.'''
    item = str(item or '').strip()
    reason = str(reason or '').strip()
    if not item:
        raise PickError('a none record needs an item')
    if not reason:
        raise PickError('a none record needs a reason')
    rec = {'kind': 'none', 'item': item, 'reason': reason, 'at': at or _now()}
    _append(feature_dir, rec)
    return rec


def _own_repos():
    from . import repo_create
    return repo_create._registered_names()


def main(argv=None) -> int:
    '''Command line. Exit 0 on success; exit 1 with the reason on stderr when a pick or none is refused, or the file cannot be read.'''
    parser = argparse.ArgumentParser(prog='adopt_picks', description='Adopt picks of one feature folder.')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('candidates', help='adopted results, with the ones code rules out and why')
    p.add_argument('feature_dir')
    p = sub.add_parser('record', help='append one pick')
    p.add_argument('feature_dir')
    p.add_argument('--item', required=True)
    p.add_argument('--url', required=True)
    p.add_argument('--name', default='')
    p.add_argument('--commit', default='')
    p.add_argument('--license', default='')
    p.add_argument('--take', required=True)
    p.add_argument('--files', required=True, help='comma-separated paths in that project')
    p.add_argument('--why', default='')
    p.add_argument('--by', required=True, help='pickedBy')
    p = sub.add_parser('none', help='record that an item was looked at and nothing fits')
    p.add_argument('feature_dir')
    p.add_argument('--item', required=True)
    p.add_argument('--reason', required=True)
    p = sub.add_parser('list', help='print the records, optionally for one item')
    p.add_argument('feature_dir')
    p.add_argument('--item', default=None)
    args = parser.parse_args(argv)

    try:
        if args.command == 'candidates':
            print(json.dumps(candidates(args.feature_dir, _own_repos()), indent=2, sort_keys=True))
            return 0
        if args.command == 'record':
            rec = record_pick(args.feature_dir, args.item, {
                'url': args.url, 'name': args.name, 'commit': args.commit, 'license': args.license,
                'take': args.take, 'files': args.files, 'why': args.why}, args.by)
            print(json.dumps(rec, indent=2, sort_keys=True))
            return 0
        if args.command == 'none':
            print(json.dumps(record_none(args.feature_dir, args.item, args.reason), indent=2, sort_keys=True))
            return 0
        rows, report = read_records(args.feature_dir)
        if report['error']:
            print(report['error'], file=sys.stderr)
            return 1
        for row in rows:
            if args.item is None or row.get('item') == args.item:
                print(json.dumps(row, sort_keys=True))
        if report['skipped']:
            print(f"skipped {report['skipped']} broken line(s)", file=sys.stderr)
        return 0
    except PickError as exc:
        print(f'refused: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
