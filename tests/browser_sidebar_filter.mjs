// Real-browser check: typing in the search box narrows the sidebar list by title, slug or repo; clearing (or Esc) restores it; the count pills do not change.
// Start a Feature Forge server, then: PLAYWRIGHT_DIR=... CHROMIUM=... FF_PORT=7599 node tests/browser_sidebar_filter.mjs
import { createRequire } from 'module';
const require = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = require('playwright-core');
const base = `http://127.0.0.1:${process.env.FF_PORT || 7599}`;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
const errs = []; page.on('pageerror', e => errs.push(String(e)));
const ok = (c, m) => { if (!c) { console.log('FAIL', m, errs); process.exitCode = 1; } else console.log('ok  ', m); };
const feats = [
  { slug: 'pipeline-claims', title: 'Pipeline claims tasks by feature rank', status: 'Planned', ticked: 0, total: 1, repo: 'agent-manager' },
  { slug: 'grill-panel', title: 'Grill panel reopen', status: 'Planned', ticked: 0, total: 1, repo: 'feature-forge' },
  { slug: 'third', title: 'Third thing', status: 'Planned', ticked: 0, total: 1, repo: '' },
];
await page.route('**/api/features', route => route.request().method() !== 'GET' ? route.continue()
  : route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(feats) }));
const slugs = () => page.$$eval('#list .card[data-s]', els => els.map(e => e.dataset.s));
try {
  await page.goto(base + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#list .card[data-s="third"]');
  const pills = await page.textContent('#filters');
  ok((await slugs()).length === 3, 'all three features listed before typing');
  await page.fill('#q', 'CLAIMS tasks');
  ok(JSON.stringify(await slugs()) === '["pipeline-claims"]', 'a title fragment (any case) leaves only the matching feature');
  ok((await page.textContent('#filters')) === pills, 'the count pills still read the same');
  await page.fill('#q', 'feature-forge');
  ok(JSON.stringify(await slugs()) === '["grill-panel"]', 'the repo matches too');
  await page.fill('#q', 'zzzz');
  ok((await page.textContent('#list')).includes('No features in this view.'), 'no match says so');
  await page.press('#q', 'Escape');
  ok((await slugs()).length === 3 && (await page.inputValue('#q')) === '', 'Esc clears the box and restores the list');
  await page.fill('#q', 'third');
  await page.fill('#q', '');
  ok((await slugs()).length === 3, 'clearing the box restores the list');
  ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'no horizontal scroll at 375 px');
  ok(errs.length === 0, 'no page errors');
} finally { await browser.close(); }
