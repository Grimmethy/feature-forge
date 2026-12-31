// Stand-in for agent-manager scripts/feature-search.js in the FF-4 tests (tests/test_feature_search_route.py and browser_search_now.mjs):
// no search and no model. It reports that it started, waits (file event, no timer) for <FAKE_CTL>/<slug>.go, and ends as that file says.
const fs = require('fs');
const path = require('path');

const slug = process.argv[2];
const ctl = process.env.FAKE_CTL;                 // set by the fake agent-manager.env: proves the env file was loaded
const root = process.env.FEATURE_SEARCH_FEATURES_ROOT;
const go = path.join(ctl, `${slug}.go`);
fs.appendFileSync(path.join(ctl, 'started.log'), `${slug}\n`);

function finish(mode) {
  if (mode === 'exit2') { console.error('feature-search: boom'); process.exit(2); }
  const status = mode === 'failed' ? 'failed' : 'done';
  fs.writeFileSync(path.join(root, slug, 'prior-art.md'), [`searched: 2026-12-13 status: ${status}`, '', 'queries:', '- github-repos: thing', '', 'rows:',
    '- a/thing https://github.com/a/thing | label: use | license: MIT | stars: 5 | last commit: 2026-12-01 | reason: does the thing', ''].join('\n'));
  process.exit(0);
}

let watcher = null;
function look() {
  if (!fs.existsSync(go)) return;
  if (watcher) watcher.close();
  finish(fs.readFileSync(go, 'utf8').trim());
}
watcher = fs.watch(ctl, look);
look();
