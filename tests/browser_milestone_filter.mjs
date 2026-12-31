// Real-browser check of the milestone filter on the checklist page at 375 px (touch, no hover) and on the desktop. All server data is faked.
// Start a throwaway server (a temp features folder, never the real one), then run:
//   python -c "import sys,tempfile;from pathlib import Path;sys.path.insert(0,'.');from server import app;app.create_app(Path(tempfile.mkdtemp())).run(host='127.0.0.1',port=7597)" &
//   PLAYWRIGHT_DIR=... CHROMIUM=... FF_PORT=7597 node tests/browser_milestone_filter.mjs
import { createRequire } from 'module';
const require = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = require('playwright-core');
const base = `http://127.0.0.1:${process.env.FF_PORT || 7597}`;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
const json = body => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
const feats = [{ slug: 'a', title: 'Milestones', status: 'Building', ticked: 0, total: 4, repo: 'a-repo', stall: null }];
const row = (id, ms, held) => ({ id, title: 'Item ' + id, ticked: false, locked: false, held: !!held, heldLine: held ? `Milestone ${ms.n}: ${ms.state}` : '', milestone: ms, meta: {}, deps: [], body: '', pieces: [], lint: [] });
const items = [row('FF-1', { n: 1, state: 'in', source: 'meta' }), row('FF-2', { n: 2, state: 'later', source: 'meta' }, true),
  row('FF-3', { n: 2, state: 'in', source: 'body' }), row('FF-4', null)];
try {
  for (const [label, viewport] of [['375px', { width: 375, height: 700 }], ['desktop', { width: 1366, height: 700 }]]) {
    const page = await browser.newPage({ viewport, hasTouch: label === '375px' });
    const errors = []; let fetched = 0;
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/api/features', r => r.fulfill(json(feats)));
    await page.route('**/api/features/order', r => r.fulfill(json({ order: ['a'], rankSync: { synced: true } })));
    await page.route('**/api/features/a/**', r => {
      const u = r.request().url();
      if (u.endsWith('/checklist')) fetched++;
      return r.fulfill(json(u.endsWith('/tree') ? [{ path: 'checklist.md', words: 9 }] : u.endsWith('/checklist') ? items : u.endsWith('/sync') ? { states: {} } : u.endsWith('/repo') ? { name: 'a-repo', exists: true } : {}));
    });
    await page.goto(base + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#list [data-s="a"], #list [data-id="a"]');
    await page.click('#list [data-s="a"], #list [data-id="a"] .row-name');
    await page.waitForSelector('#view .row[data-item="FF-1"]');
    const ids = () => page.$$eval('#ckrows .row', rs => rs.map(r => r.dataset.item));
    const btn = k => `#msbox [data-msfilter="${k}"]`;
    ok((await page.$$eval('#msbox button', bs => bs.map(b => b.textContent))).join('|') === 'All (4)|Milestone 1 (1)|Milestone 2 (2)|Held (1)|No milestone (1)', label + ': the bar lists All, each milestone, Held, No milestone with counts');
    ok((await ids()).length === 4, label + ': all four rows to start');
    const wide = () => page.evaluate(() => [document.documentElement.scrollWidth, ...[...document.querySelectorAll('#view,#main,#body,#msbox')].filter(e => e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1).map(e => e.id)]);
    const small = () => page.$$eval('#msbox button', bs => bs.filter(b => { const r = b.getBoundingClientRect(); return r.height < 40 || r.width < 40; }).map(b => b.textContent));
    if (label === '375px') {
      ok((await small()).length === 0, 'the filter buttons are at least 40 px to tap ' + (await small()).join());
      ok(JSON.stringify(await wide()) === '[375]', 'no sideways scroll with the bar ' + JSON.stringify(await wide()));
    }
    const before = fetched;
    if (label === '375px') await page.tap(btn('2')); else await page.click(btn('2'));
    ok(JSON.stringify(await ids()) === '["FF-2","FF-3"]', label + ': Milestone 2 shows FF-2 and FF-3');
    ok(await page.getAttribute(btn('2'), 'aria-pressed') === 'true' && await page.getAttribute(btn('all'), 'aria-pressed') === 'false', label + ': the pressed button says so');
    ok(fetched === before, label + ': a tap fetches nothing');
    await page.click(btn('held')); ok(JSON.stringify(await ids()) === '["FF-2"]', label + ': Held shows only the held item');
    await page.click(btn('none')); ok(JSON.stringify(await ids()) === '["FF-4"]', label + ': No milestone shows FF-4');
    await page.click(btn('all')); ok((await ids()).length === 4, label + ': All brings every row back');
    ok((await page.textContent('.row[data-item="FF-1"]')).includes('Milestone 1'), label + ': a row carries its milestone tag');
    ok(errors.length === 0, `${label}: no page errors ${errors.slice(0, 3).join(' | ')}`);
    await page.close();
  }
} finally { await browser.close(); }
