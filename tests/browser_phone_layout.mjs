// Real-browser check of the phone layout (max-width 420px) at 375 px: no sideways scroll, the list fills the width, the detail pane slides in
// over it (never beside it), the controls behind the menu button, tap targets of at least 40 px, typing in the search box; and the desktop
// layout unchanged. All server data is faked. Start a Feature Forge server, then:
//   PLAYWRIGHT_DIR=... CHROMIUM=... FF_PORT=7599 node tests/browser_phone_layout.mjs
import { createRequire } from 'module';
const require = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = require('playwright-core');
const base = `http://127.0.0.1:${process.env.FF_PORT || 7599}`;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
const json = body => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
const long = 'A feature with a title long enough to wrap over several lines of a narrow phone screen';
const feats = [{ slug: 'a', title: long, status: 'Building', ticked: 1, total: 3, repo: 'a-repo-with-a-very-long-name',
  stall: { colour: 'red', line: 'FF-2 blocked · 2h', more: 0, detail: 'x'.repeat(300) } }];
const items = [{ id: 'FF-1', title: long, ticked: false, meta: {}, deps: [], body: 'see ' + 'https://example.invalid/'.repeat(8), pieces: [], lint: [] }];
try {
  for (const [label, viewport] of [['375px', { width: 375, height: 700 }], ['desktop', { width: 1366, height: 700 }]]) {
    const page = await browser.newPage({ viewport, hasTouch: label === '375px' });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/api/features', r => r.fulfill(json(feats)));
    await page.route('**/api/features/order', r => r.fulfill(json({ order: ['a'], rankSync: { synced: true } })));
    await page.route('**/api/rank-changes', r => r.fulfill(json([])));
    await page.route('**/api/features/a/**', r => {
      const u = r.request().url();
      return r.fulfill(json(u.endsWith('/tree') ? [{ path: 'checklist.md', words: 9 }, { path: 'request.md', words: 2 }]
        : u.endsWith('/checklist') ? items : u.endsWith('/sync') ? { states: {} } : u.endsWith('/repo') ? { name: 'a-repo', exists: true } : {}));
    });
    const box = sel => page.$eval(sel, e => { const b = e.getBoundingClientRect(), s = getComputedStyle(e); return { x: b.x, y: b.y, w: b.width, h: b.height, seen: s.visibility !== 'hidden' && s.display !== 'none' && b.width > 0 && b.x < innerWidth }; });
    const small = () => page.evaluate(() => [...document.querySelectorAll('button,input:not([type=checkbox]),select,textarea,[data-stall],.f,.row-name,.row-action')]
      .filter(e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== 'hidden' && b.x < innerWidth; })
      .filter(e => e.getBoundingClientRect().height < 40 || e.getBoundingClientRect().width < 40).map(e => e.id || e.className || e.tagName));
    const wide = () => page.evaluate(() => [document.documentElement.scrollWidth, ...[...document.querySelectorAll('#side,#list,#main,#view,#body,#tree,#top')]
      .filter(e => getComputedStyle(e).display !== 'none' && e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1).map(e => e.id)]);
    await page.goto(base + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#list [data-s="a"], #list [data-id="a"]');
    const card = '#list [data-s="a"], #list [data-id="a"] .row-name';
    if (label === '375px') {
      const side = await box('#side'), list = await box('#list');
      ok(side.w === 375 && list.w === 375, 'the list fills the width');
      ok(!(await box('#main')).seen, 'the detail pane is not beside the list');
      ok((await box('#bMenu')).seen && (await box('#q')).seen && (await box('#filters')).seen, 'top bar: menu button, search, filter chips');
      ok(!(await box('#bBoard')).seen && !(await box('#bSort')).seen, 'the other controls wait behind the menu button');
      await page.click('#bMenu');
      ok((await box('#bBoard')).seen && (await box('#bSort')).seen && (await box('#bSearchAll')).seen && (await box('#bSweep')).seen, 'the menu button shows them');
      ok((await small()).length === 0, 'list and menu: tap targets at least 40 px ' + (await small()).join());
      ok(JSON.stringify(await wide()) === '[375]', 'list: no sideways scroll ' + JSON.stringify(await wide()));
      await page.click('#bMenu');
      await page.click('#q'); await page.keyboard.type('phone screen');
      ok((await page.inputValue('#q')) === 'phone screen', 'typing in the search box works');
      await page.click(card);
      await page.waitForSelector('#view .row[data-item="FF-1"]');
      ok((await box('#view .row[data-item="FF-1"]')).seen, '#view .row[data-item="FF-1"] is drawn');
      await page.waitForTimeout(400);
      const main = await box('#main');
      ok(main.seen && main.x === 0 && main.w === 375, 'a tap on the card slides the detail pane over the list');
      ok((await small()).filter(x => x !== 'bNew' && x !== 'bMenu').length === 0, 'detail: tap targets at least 40 px ' + (await small()).join());
      ok(JSON.stringify(await wide()) === '[375]', 'detail: no sideways scroll ' + JSON.stringify(await wide()));
      await page.click('#bBack');
      await page.waitForTimeout(400);
      ok(!(await box('#main')).seen, 'the back button returns to the list');
      ok((await page.inputValue('#q')) === 'phone screen', '#q still holds the filter text after Back');
      await page.click('#bNew'); await page.waitForTimeout(400);
      ok((await box('#nt')).seen, '+ New opens its form in the detail pane');
      await page.click('#nt'); await page.keyboard.type('A title');
      ok((await page.inputValue('#nt')) === 'A title', 'typing in the form works');
      await page.unroute('**/api/features/a/**');
      await page.route('**/api/features/a/tree', r => r.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ message: 'no tree here' }) }));
      await page.click('#bBack'); await page.waitForTimeout(400);
      await page.click(card);
      await page.waitForSelector('#view', { timeout: 3000 });
      const warnText = await page.evaluate(() => { const v = document.querySelector('#view'); return v ? v.textContent : ''; });
      ok(warnText.includes('could not be opened'), '#view shows "could not be opened" for a 404 tree ' + warnText.slice(0, 80));
      await page.unroute('**/api/features/a/tree');
      // Rank changes: the chip sits above the list, Undo is at least 44 px high, and a failed read shows its words on the chip.
      await page.route('**/api/rank-changes', r => r.fulfill(json([{ entry_id: 'a', old_rank: 2, new_rank: 1, old_index: 1, reason: 'owner', event: 'reorder', at: '2026-12-23T09:00:00+00:00' }])));
      await page.goto(base + '/', { waitUntil: 'domcontentloaded' });
      await page.waitForSelector('#rank-changes-chip [data-feature="rank-changes"]');
      const chipAbove = await page.evaluate(() => document.querySelector('#rank-changes-chip').getBoundingClientRect().bottom <= document.querySelector('#filters').getBoundingClientRect().top);
      ok(chipAbove, 'rank changes: the chip sits above #filters');
      await page.click('#rank-changes-chip [data-feature="rank-changes"]');
      await page.waitForSelector('#view .rc-undo');
      const undoBox = await box('#view .rc-undo');
      ok(undoBox.h >= 44, 'rank changes: Undo is at least 44 px high ' + undoBox.h);
      ok(JSON.stringify(await wide()) === '[375]', 'rank changes list: no sideways scroll ' + JSON.stringify(await wide()));
      await page.unroute('**/api/rank-changes');
      await page.route('**/api/rank-changes', r => r.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: 'boom' }) }));
      await page.goto(base + '/', { waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => document.querySelector('#rank-changes-chip').textContent.includes('could not be read'));
      ok((await page.$$('#list [data-s="a"], #list [data-id="a"]')).length > 0, 'rank changes read failure: the chip says so and the feature list still has rows');
      await page.unroute('**/api/rank-changes');
    } else {
      const side = await box('#side'), main = await box('#main');
      ok(side.w === 340 && main.seen && main.x === 340, 'desktop: list and detail side by side as before');
      ok(!(await box('#bMenu')).seen && (await box('#bBoard')).seen && (await box('#bSort')).seen, 'desktop: no menu button, all controls shown');
      await page.click(card);
      await page.waitForSelector('#view .row[data-item="FF-1"]');
      ok(!(await box('#bBack')).seen, 'desktop: no back button');
    }
    ok(errors.length === 0, `${label}: no page errors ${errors.slice(0, 3).join(' | ')}`);
    await page.close();
  }
} finally { await browser.close(); }
