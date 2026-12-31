// Real-browser check at 375 px: the Grill panel lists a session that is still open and reopens it with its saved transcript (grill routes mocked).
// Start a Feature Forge server whose features folder holds alpha/request.md ("# alpha\n\nrepo: none\n"), then:
//   PLAYWRIGHT_DIR=... CHROMIUM=... FF_PORT=7599 node tests/browser_grill_reopen.mjs
import { createRequire } from 'module';
const require = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = require('playwright-core');
const base = `http://127.0.0.1:${process.env.FF_PORT || 7599}`;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
const errs = []; page.on('pageerror', e => errs.push(String(e)));
const ok = (c, m) => { if (!c) { console.log('FAIL', m, errs); process.exitCode = 1; } else console.log('ok  ', m); };
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const meta = { id: 'chat-1', feature: 'alpha', node: 'feature', started: '2026-12-01T10:00:00', turns: 2, seeded: true, saved: false, provider: 'local', model: 'm' };
let sessions = [meta, { ...meta, id: 'chat-0', started: '2026-11-30T09:00:00', ended: '2026-11-30T09:30:00' }, { ...meta, id: 'chat-9', node: 'FF-3' }];
let getFails = false;
await page.route('**/api/grill/alpha/sessions', r => json(r, sessions));
await page.route('**/api/grill/alpha/chat-1', r => getFails ? json(r, { error: 'chat plugin unavailable: refused' }, 502)
  : json(r, { meta, transcript: [{ role: 'user', text: 'SEED PROMPT' }, { role: 'assistant', text: 'Q1 which repo?' }, { role: 'user', text: 'alpha' }, { role: 'assistant', text: 'Q2 tests?' }] }));
const text = sel => page.textContent(sel);
try {
  await page.goto(base + '/', { waitUntil: 'load' });
  await page.click('.card[data-s="alpha"]');
  await page.waitForSelector('#bGrill', { state: 'visible' });
  await page.click('#bGrill'); await page.waitForSelector('#grill', { state: 'visible' });
  await page.waitForSelector('#gresume [data-resume]');
  const btns = await page.$$eval('#gresume [data-resume]', b => b.map(x => x.dataset.resume));
  ok(JSON.stringify(btns) === '["chat-1"]', 'only the open session of this item is offered (not the ended one, not another item\'s)');
  ok(await page.isVisible('#gstart'), 'Start the interview is still offered');
  getFails = true;
  await page.click('[data-resume="chat-1"]');
  await page.waitForFunction(() => document.querySelector('#gt').innerText.includes('Could not reopen the session: chat plugin unavailable'));
  ok(await page.isVisible('#gstart') && !(await page.isDisabled('[data-resume="chat-1"]')), 'a refused reopen says why and leaves Start and the button usable');
  getFails = false;
  await page.click('[data-resume="chat-1"]');
  await page.waitForFunction(() => document.querySelector('#gt').innerText.includes('Q2 tests?'));
  const t = await text('#gt');
  ok(t.includes('Q1 which repo?') && t.includes('alpha') && !t.includes('SEED PROMPT'), 'the transcript is replayed without the opening prompt');
  ok(await page.isVisible('#gin') && !(await page.isVisible('#gstart')), 'the answer box shows and Start is hidden');
  ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'no horizontal scroll at 375 px');
  ok(errs.length === 0, 'no page errors');
} finally { await browser.close(); }
