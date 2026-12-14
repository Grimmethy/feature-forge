// Real-browser test of "Search now" and "Search all filtered" (prior-art entry FF-4). It starts its own server on a temp features folder, a temp
// HOME and a stand-in agent-manager checkout (tests/fixtures/fake-feature-search.js): no search, no model, nothing live is touched.
//   PLAYWRIGHT_DIR=... CHROMIUM=... [FF_PYTHON=...] [FF_PORT=7597] [SHOTS=<dir>] node tests/browser_search_now.mjs
import { createRequire } from 'module';
import { spawn } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';
import { fileURLToPath } from 'url';
const require = createRequire((process.env.PLAYWRIGHT_DIR || '/media/model-cache/github/uxforge') + '/node_modules/');
const { chromium } = require('playwright-core');
const here = path.dirname(fileURLToPath(import.meta.url));
const port = process.env.FF_PORT || 7597;
const base = `http://127.0.0.1:${port}`;

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ff-search-'));
const dir = (...p) => { const d = path.join(tmp, ...p); fs.mkdirSync(d, { recursive: true }); return d; };
const features = dir('features'), ctl = dir('ctl'), home = dir('home'), core = path.join(tmp, 'core');
fs.copyFileSync(path.join(here, 'fixtures', 'fake-feature-search.js'), path.join(dir('core', 'scripts'), 'feature-search.js'));
fs.writeFileSync(path.join(core, 'agent-manager.env'), `FAKE_CTL=${ctl}\n`);
for (const s of ['alpha', 'beta']) fs.writeFileSync(path.join(dir('features', s), 'request.md'), `# ${s}\n\nrepo: none\n`);
const release = (slug, mode = 'ok') => { fs.writeFileSync(path.join(ctl, `${slug}.tmp`), mode); fs.renameSync(path.join(ctl, `${slug}.tmp`), path.join(ctl, `${slug}.go`)); };

const code = 'import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from server.app import create_app; create_app(Path(sys.argv[2])).run(host="127.0.0.1", port=int(sys.argv[3]), threaded=True)';
const server = spawn(process.env.FF_PYTHON || 'python3', ['-I', '-c', code, path.join(here, '..'), features, String(port)],
  { stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, HOME: home, AGENT_MANAGER_CORE_REPO_ROOT: core } });
let serverOut = '';
await new Promise((resolve, reject) => {
  const ready = d => { serverOut += String(d); if (serverOut.includes('Running on')) resolve(); };
  server.stdout.on('data', ready);
  server.stderr.on('data', ready);
  server.on('exit', c => reject(new Error(`server exited ${c}: ${serverOut}`)));
});

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] });
const page = await browser.newPage({ viewport: { width: 1400, height: 850 } });
const errs = []; page.on('pageerror', e => errs.push(String(e)));
const ok = (c, m) => { if (!c) { console.log('FAIL', m, errs); process.exitCode = 1; } else console.log('ok  ', m); };
const wait = sel => page.waitForSelector(sel, { timeout: 15000 });
const text = sel => page.textContent(sel);
const shot = async name => { if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, name + '.png') }); };
const height = sel => page.$eval(sel, e => e.getBoundingClientRect().height);

try {
  await page.goto(base + '/', { waitUntil: 'load', timeout: 20000 });
  await page.click('.card[data-s="alpha"]');
  await wait('#view h1');                 // the feature's first file has rendered: a later click is not overwritten by it
  await page.click('#tree .f[data-p="prior-art.md"]');
  await wait('[data-pa-search]');
  ok((await text('.pa-state')).includes('No prior-art search yet'), 'a feature with no prior-art.md has a panel with Search now');
  await shot('1-not-searched');

  await page.click('[data-pa-search]');
  await wait('#paRun [data-pa-run="running"]');
  ok(true, 'pressing Search now shows running');
  await page.click('[data-pa-search]');
  await wait('#paRun [data-pa-run="refused"]');
  ok((await text('#paRun')).includes('already running'), `a second press is refused with a reason: ${await text('#paRun')}`);
  await shot('2-refused');
  release('alpha');
  await wait('[data-pa-row="https://github.com/a/thing"]');
  ok((await text('#paRun')).includes('Search done'), 'when the run ends the panel reloads prior-art.md and shows the rows, without a refresh');
  await shot('3-rows');

  // Search all filtered: two presses, one run at a time, the panel of the queued feature follows
  await page.click('#bSearchAll');
  ok((await text('#bSearchAll')).includes('Press again to search 2'), 'the first press only says how many');
  ok(fs.readFileSync(path.join(ctl, 'started.log'), 'utf8').split('\n').filter(Boolean).length === 1, 'the first press started nothing');
  fs.rmSync(path.join(ctl, 'alpha.go'));
  await page.click('#bSearchAll');
  await wait('#searchAllLine [data-pa-batch="running"]');
  await page.click('.card[data-s="beta"]');
  await wait('#view h1');
  await page.click('#tree .f[data-p="prior-art.md"]');
  await wait('#paRun [data-pa-run="queued"]');
  ok(true, 'the second feature shows queued while the first runs');
  release('alpha', 'exit2');
  await wait('#paRun [data-pa-run="running"]');
  release('beta');
  await wait('#searchAllLine [data-pa-batch="done"]');
  await wait('[data-pa-row="https://github.com/a/thing"]');
  ok((await text('#searchAllLine')).includes('Searched 2 of 2') && (await text('#searchAllLine')).includes('1 failed: alpha'), `the list line ends with the count and the failure: ${await text('#searchAllLine')}`);
  await shot('4-all');

  await page.setViewportSize({ width: 375, height: 812 });
  await page.reload({ waitUntil: 'load' });
  await page.click('.card[data-s="alpha"]');
  await wait('#view h1, [data-pa-search]');
  const entry = await height('#tree .f[data-p="prior-art.md"]');
  await page.$eval('#tree .f[data-p="prior-art.md"]', e => e.click());
  await wait('[data-pa-search]');
  const sizes = [await height('[data-pa-search]'), await height('#bSearchAll'), entry];
  sizes.push(await page.$eval('[data-pa-search]', e => e.getBoundingClientRect().width));
  ok(sizes.every(h => h >= 40), `at 375 px Search now, Search all filtered and the panel entry are at least 40 px (heights, then Search now's width): ${sizes.join(', ')}`);
  console.log('375 px widths (main column, Search now):', await page.$eval('#main', e => e.getBoundingClientRect().width), await page.$eval('[data-pa-search]', e => e.getBoundingClientRect().width));
  await shot('5-phone');

  ok(errs.length === 0, 'no page errors');
} finally {
  for (const s of ['alpha', 'beta']) if (!fs.existsSync(path.join(ctl, `${s}.go`))) release(s);
  await browser.close();
  server.kill();
  fs.rmSync(tmp, { recursive: true, force: true });
}
