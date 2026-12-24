// Real-browser check of the Grill panel model badge, override and refusal, against stubbed routes.
// Needs playwright-core (PLAYWRIGHT_DIR, a folder holding node_modules/playwright-core) and a Chromium (CHROMIUM, the executable).
// Serves web/ itself on 7497 and stubs the API, so no model and no backend are needed.
// Run: PLAYWRIGHT_DIR=... CHROMIUM=... node tests/browser/grill-panel-model.check.js
const http = require('http');
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');
const req = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = req('playwright-core');
const webDir = path.join(__dirname, '..', '..', 'web');
const starts = [];
let refuse = false;
const json = (res, code, o) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(o)); };
const server = http.createServer((rq, res) => {
  let body = ''; rq.on('data', c => body += c); rq.on('end', () => {
    const u = rq.url.split('?')[0];
    if (rq.method === 'POST' && u === '/api/grill/start') {
      const b = JSON.parse(body || '{}'); starts.push(b);
      if (refuse) return json(res, 409, { error: 'No model available', reasons: { local: 'local model is busy', cloud: 'no cloud lane is available' } });
      if (b.provider === 'claude') return json(res, 201, { id: 's2', lane: 'cloud', forced: true, reason: 'You chose Cloud lane' });
      return json(res, 201, { id: 's1', lane: 'local', model: 'ornith:35b' });
    }
    if (rq.method === 'POST' && u.endsWith('/begin')) {
      res.writeHead(200, { 'Content-Type': 'text/event-stream' });
      res.end('data: ' + JSON.stringify({ type: 'chunk', text: 'Q1?' }) + '\n\n' + 'data: ' + JSON.stringify({ type: 'done' }) + '\n\n'); return;
    }
    if (u === '/api/features') return json(res, 200, [{ slug: 'f1', title: 'F1', status: 'Grilling' }]);
    if (rq.method === 'GET' && u.startsWith('/api/')) return json(res, 200, {});
    const f = path.join(webDir, u === '/' ? 'index.html' : u.slice(1));
    if (f.startsWith(webDir) && fs.existsSync(f)) { res.writeHead(200, { 'Content-Type': f.endsWith('.js') ? 'text/javascript' : 'text/html' }); res.end(fs.readFileSync(f)); }
    else { res.writeHead(404); res.end(); }
  });
});
(async () => {
  await new Promise(r => server.listen(7497, '127.0.0.1', r));
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
  const page = await browser.newPage();
  const ok = (c, m) => { if (!c) { console.log('FAIL', m); process.exitCode = 1; } else console.log('ok  ', m); };
  try {
    await page.goto('http://127.0.0.1:7497/', { waitUntil: 'load' });
    // open the panel directly with a current feature
    await page.evaluate(() => { cur = 'f1'; openGrill(); });
    await page.waitForSelector('#grill', { state: 'visible' });
    await page.click('#gstart');
    await page.waitForFunction(() => document.querySelector('#gt').innerText.includes('Q1?'));
    ok((await page.textContent('#gmodel')) === 'local ornith:35b', 'the model name shows after the session starts');
    ok((await page.textContent('#gt [data-testid="grill-reply-model"]')) === 'local ornith:35b', 'the model name shows on the reply');
    ok(starts[0] && starts[0].provider === undefined, 'default start sends no provider');
    // override applies to the NEXT session only
    await page.selectOption('#gmodelsel', 'claude');
    ok((await page.textContent('#gmodel')) === 'local ornith:35b', 'changing the override does not change the running session');
    await page.evaluate(() => gReset());
    await page.click('#gstart');
    await page.waitForFunction(() => document.querySelector('#gmodel').textContent === 'cloud lane');
    ok(starts[1] && starts[1].provider === 'claude', 'the next start request carries the override');
    ok((await page.textContent('#gmodelwhy')).includes('You chose Cloud lane'), 'the forced reason is shown');
    // refusal shows both reasons
    await page.evaluate(() => gReset());
    refuse = true;
    await page.click('#gstart');
    await page.waitForFunction(() => document.querySelector('#gmodelwhy').textContent.includes('no cloud lane'));
    const why = await page.textContent('#gmodelwhy');
    ok(why.includes('local model is busy') && why.includes('no cloud lane is available'), 'a refusal shows both reasons');
  } catch (e) { console.log('FAIL', e.message); process.exitCode = 1; }
  await browser.close(); server.close();
})();
