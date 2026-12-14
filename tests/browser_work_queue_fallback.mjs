// Real-browser check: with the work-queue module missing or its index.js throwing, the page still lists the features and says so.
// Start a Feature Forge server, then: PLAYWRIGHT_DIR=... CHROMIUM=... FF_PORT=7599 node tests/browser_work_queue_fallback.mjs
import { createRequire } from 'module';
const require = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = require('playwright-core');
const base = `http://127.0.0.1:${process.env.FF_PORT || 7599}`;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
const feats = [{ slug: 'a', title: 'Alpha', status: 'Planned', ticked: 0, total: 1, repo: '' }];
const NOTE = 'Work queue module not loaded — using legacy list.';
const CASES = [
  ['the module folder is gone', '**/vendor/work-queue/**', r => r.fulfill({ status: 404, body: 'not found' }), true],
  ['index.js throws', '**/vendor/work-queue/index.js', r => r.fulfill({ status: 200, contentType: 'application/javascript', body: 'throw new Error("broken")' }), true],
  ['the module loads', null, null, false],
];
try {
  for (const [name, url, answer, missing] of CASES) {
    const page = await browser.newPage({ viewport: { width: 375, height: 700 } });
    const logged = [];
    page.on('console', m => { if (m.type() === 'error') logged.push(m.text()); });
    await page.route('**/api/features', r => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(feats) }));
    await page.route('**/api/features/order', r => r.fulfill({ status: 200, contentType: 'application/json', body: '{"order":[],"rankSync":null}' }));
    if (url) await page.route(url, answer);
    await page.goto(base + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#list [data-s="a"], #list [data-id="a"]');
    ok((await page.isVisible('#wqNote')) === missing, `${name}: note ${missing ? 'shown' : 'hidden'}`);
    if (missing) {
      ok((await page.textContent('#wqNote')) === NOTE, `${name}: the note reads as specified`);
      ok((await page.$('#list .card[data-s="a"]')) !== null, `${name}: the legacy list shows the feature`);
      ok(logged.some(t => t.includes('work-queue module not loaded')), `${name}: the error is logged`);
    }
    await page.close();
  }
} finally { await browser.close(); }
