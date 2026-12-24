#!/usr/bin/env python3
"""One-time cleanup: remove the Done features still named in features/order.json, close the gaps, push ranks once, log what was removed.

  python3 scripts/cleanup_done_order.py [--root <features folder>]            dry run: lists what would be removed, changes nothing
  python3 scripts/cleanup_done_order.py [--root <features folder>] --apply    removes them in one atomic write and pushes the ranks once

One line per removed slug goes to stdout. The rank push is the one a reorder uses (/api/feature-rank); a failed push is recorded in
<root>/.rank-sync.json and shown in the page as "Rank not synced", it does not undo the cleanup.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import order_sync  # noqa: E402


def main(argv=None, push=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=None, help="features folder (default: the repo's features/)")
    ap.add_argument("--apply", action="store_true", help="really remove and push; without it nothing changes")
    a = ap.parse_args(argv)
    res = order_sync.cleanup(Path(a.root) if a.root else None, dry_run=not a.apply, push=push)
    print(("DRY RUN (nothing changed)" if res["dry_run"] else "APPLIED") + f": {len(res['removed'])} Done slug(s) in order.json")
    for i, slug in enumerate(res["removed"], 1):
        print(f"  {'would remove' if res['dry_run'] else 'removed'} {i}: {slug}")
    print(f"order.json {'would name' if res['dry_run'] else 'now names'} {res['kept']} feature(s); ranks pushed: {res['pushed']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
