// New feature form: similar-features list while typing.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const simStart = html.indexOf('let simTimer');
const simEnd = html.indexOf('async function runSearch(){');
const simSource = simStart >= 0 && simEnd > simStart ? html.slice(simStart, simEnd) : '';

function loadWiring() {
  const els = {};
  const $ = (id) => {
    if (!els[id]) {
      els[id] = {
        id, value: '', hidden: false, listeners: {}, children: [],
        addEventListener(ev, fn) { this.listeners[ev] = fn; },
        replaceChildren(...c) { this.children = c; },
        append(...c) { this.children.push(...c); },
      };
    }
    return els[id];
  };
  const timers = { armed: [], cleared: [] };
  let nextId = 1;
  const apiCalls = [];
  let apiResult = { features: [] };
  const ctx = {
    $,
    setTimeout: (fn, ms) => { const id = nextId++; timers.armed.push({ id, fn, ms }); return id; },
    clearTimeout: (id) => { timers.cleared.push(id); },
    api: async (url) => { apiCalls.push(url); return apiResult; },
    openFeature() {},
    document: { createElement: () => ({ children: [], append(...c) { this.children.push(...c); } }) },
  };
  vm.createContext(ctx);
  vm.runInContext(simSource + '\nwireSimilar();', ctx);
  return { $, timers, apiCalls, setApiResult: (r) => { apiResult = r; } };
}

test('similar container sits between #nr and the Create div in newForm()', () => {
  const nf = html.slice(html.indexOf('function newForm(){'), html.indexOf('async function runSearch(){'));
  const nrAt = nf.indexOf('id="nr"');
  const simAt = nf.indexOf('id="similar"');
  const createAt = nf.indexOf('Create</button>');
  assert.ok(nrAt >= 0 && simAt > nrAt && createAt > simAt, 'order is #nr, #similar, Create');
});

test('index.html adds no setInterval', () => {
  assert.doesNotMatch(html, /setInterval/);
});

test('input handler clears the pending timer before arming a 300ms timeout; fetch does not re-arm', () => {
  const clr = simSource.indexOf('clearTimeout(simTimer)');
  const arm = simSource.indexOf('setTimeout(fetchSimilar,300)');
  assert.ok(clr >= 0 && arm > clr, 'clearTimeout precedes setTimeout(fetchSimilar,300)');
  const fetchBody = simSource.slice(simSource.indexOf('async function fetchSimilar'));
  assert.ok(!fetchBody.includes('setTimeout'), 'fetchSimilar does not call setTimeout');
});

test('similar-list code never uses innerHTML', () => {
  assert.ok(simSource.length > 0, 'similar block found');
  assert.doesNotMatch(simSource, /innerHTML/);
});

test('each keystroke cancels the pending timer and arms a new 300ms one', () => {
  const env = loadWiring();
  env.$('nt').value = 'D'; env.$('nt').listeners.input();
  env.$('nt').value = 'Da'; env.$('nt').listeners.input();
  assert.equal(env.timers.armed.length, 2);
  assert.ok(env.timers.cleared.includes(env.timers.armed[0].id));
  assert.equal(env.timers.armed[1].ms, 300);
});

test('clearing both fields hides #similar and cancels the pending timer', () => {
  const env = loadWiring();
  env.$('nt').value = 'Dark mode';
  env.$('nt').listeners.input();
  env.$('nt').value = '';
  env.$('nt').listeners.input();
  assert.equal(env.$('similar').hidden, true);
  assert.ok(env.timers.cleared.includes(env.timers.armed[0].id));
  assert.equal(env.timers.armed.length, 1, 'no new timer armed when cleared');
});

test('results render titles as text and link to the feature', async () => {
  const env = loadWiring();
  env.setApiResult({ features: [{ title: '<b>Dark</b> mode', slug: 'dark-mode', state: 'Done' }] });
  env.$('nt').value = 'dark';
  env.$('nt').listeners.input();
  await env.timers.armed[0].fn();
  assert.ok(env.apiCalls[0].includes('/api/features/similar?title=dark'));
  const box = env.$('similar');
  assert.equal(box.hidden, false);
  const row = box.children.find((c) => c.className === 'sim-row');
  assert.ok(row, 'row rendered');
  const link = row.children.find((c) => c.href === '#');
  assert.equal(link.textContent, '<b>Dark</b> mode');
});

// In-page "Add to <closest feature> instead?" question on Create (piece 3b).
function loadDup() {
  const els = {};
  const mk = (id) => ({
    id, value: '', hidden: true, children: [], className: '', textContent: '',
    replaceChildren(...c) { this.children = c; },
    append(...c) { this.children.push(...c); },
  });
  const $ = (id) => (els[id] = els[id] || mk(id));
  const opened = [];
  const ctx = {
    $, setTimeout: () => 1, clearTimeout() {}, api: async () => ({ features: [] }),
    openFeature: (s) => { opened.push(s); },
    document: { createElement: () => mk('') },
  };
  vm.createContext(ctx);
  vm.runInContext(simSource, ctx);
  return { ctx, $, opened };
}
const FEATS = [{ title: 'Dark mode', slug: 'dark-mode', state: 'Done' }, { title: 'Themes', slug: 'themes', state: 'Filed' }];

test('dupAsk shows the question naming the closest feature with Open and Create new anyway buttons', () => {
  const env = loadDup();
  env.ctx.dupAsk(FEATS, () => {});
  const box = env.$('dupq');
  assert.equal(box.hidden, false);
  const texts = box.children.map((c) => c.textContent);
  assert.ok(texts.includes('Add to Dark mode instead?'));
  assert.ok(texts.includes('Open Dark mode'));
  assert.ok(texts.includes('Create new anyway'));
});

test('Open navigates to the closest feature and does not create', () => {
  const env = loadDup();
  let created = 0;
  env.ctx.dupAsk(FEATS, () => { created++; });
  env.$('dupq').children.find((c) => c.textContent === 'Open Dark mode').onclick();
  assert.deepEqual(env.opened, ['dark-mode']);
  assert.equal(created, 0);
  assert.equal(env.$('dupq').hidden, true);
});

test('Create new anyway proceeds and records the reason; empty reason becomes "no reason given"', () => {
  const env = loadDup();
  let created = 0;
  env.ctx.dupAsk(FEATS, () => { created++; });
  env.$('dupq').children.find((c) => c.textContent === 'Create new anyway').onclick();
  assert.equal(created, 1);
  assert.equal(vm.runInContext('dupInfo.reason', env.ctx), 'no reason given');
  assert.equal(vm.runInContext('dupInfo.slugs.join(",")', env.ctx), 'dark-mode');   // only the match the question shows, not every similar feature (row 2742)
  env.ctx.dupAsk(FEATS, () => {});
  const box = env.$('dupq');
  box.children.find((c) => c.id === 'dupreason').value = '  different repo ';
  box.children.find((c) => c.textContent === 'Create new anyway').onclick();
  assert.equal(vm.runInContext('dupInfo.reason', env.ctx), 'different repo');
});

test('dupAsk with no similar features shows nothing', () => {
  const env = loadDup();
  env.ctx.dupAsk([], () => {});
  assert.equal(env.$('dupq').hidden, true);
});

test('Create submit handler asks only when similar features exist; the form has #dupq and a 44px tap target', () => {
  const nf = html.slice(html.indexOf('function newForm(){'), html.indexOf('async function runSearch(){'));
  assert.match(nf, /id="dupq"/);
  assert.match(nf, /if\(simFeats\.length\)\{dupAsk\(simFeats,doCreate\);return\}/);
  assert.match(html, /#dupq button\{min-height:44px/);
});

test('fetchSimilar keeps the list for the Create question and clearing the fields drops it', async () => {
  const env = loadDup();
  env.ctx.api = async () => ({ features: FEATS });
  env.$('nt').value = 'dark';
  await env.ctx.fetchSimilar();
  assert.equal(vm.runInContext('simFeats.length', env.ctx), 2);
  env.ctx.simClear();
  assert.equal(vm.runInContext('simFeats.length', env.ctx), 0);
});

test('Create sends the duplicate check to POST /api/features only when the question was answered', () => {
  const at = html.indexOf('async function doCreate(){');
  const body = html.slice(at, html.indexOf('let simTimer'));
  assert.match(body, /if\(dupInfo\)payload\.checked_for_duplicates=dupInfo/);
  assert.match(body, /post\('\/api\/features',payload\);dupInfo=null/);
});

// Page test for the duplicate question (piece 3d): the real newForm(), submit handler and doCreate() from index.html run against a
// mock page and a mock server, so the whole Create flow is exercised, not only dupAsk().
function loadPage(similar) {
  const els = {};
  const mk = (id) => ({
    id, value: '', hidden: true, children: [], className: '', textContent: '', innerHTML: '', style: {}, listeners: {},
    addEventListener(ev, fn) { this.listeners[ev] = fn; },
    replaceChildren(...c) { this.children = c; },
    append(...c) { this.children.push(...c); },
  });
  const $ = (id) => (els[id] = els[id] || mk(id));
  const posts = [], opened = [], timers = [];
  const ctx = {
    $, document: { createElement: () => mk('') },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, clearTimeout() {},
    api: async () => ({ features: similar }),
    post: async (url, body) => { posts.push({ url, body }); return { slug: 'created-slug' }; },
    loadLibrary: async () => {}, openFeature: async (s) => { opened.push(s); }, toast() {},
    renderList() {}, showButtons() {}, clearMain() {}, showDetail() {},
  };
  vm.createContext(ctx);
  const src = html.slice(html.indexOf('function newForm(){'), html.indexOf('async function runSearch(){'));
  vm.runInContext(src + '\nnewForm();', ctx);
  return { $, posts, opened, timers, submit: () => $('nf').onsubmit({ preventDefault() {} }) };
}
// Types into the form and lets the 300 ms timer fire, as a person pausing before pressing Create.
async function type(page, title, text) {
  page.$('nt').value = title; page.$('nr').value = text || '';
  page.$('nt').listeners.input();
  await page.timers[page.timers.length - 1].fn();
}
const SIMILAR = [{ title: 'Night theme', slug: 'night-theme', state: 'Filed' }];
const buttons = (page) => page.$('dupq').children.filter((c) => c.textContent && !c.id && c.onclick);

test('page: Create with a similar feature shows the question and does not create yet', async () => {
  const page = loadPage(SIMILAR);
  await type(page, 'Dark mode', 'Make it dark.');
  await page.submit();
  assert.equal(page.$('dupq').hidden, false);
  assert.ok(page.$('dupq').children.some((c) => c.textContent === 'Add to Night theme instead?'));
  assert.deepEqual(buttons(page).map((b) => b.textContent), ['Open Night theme', 'Create new anyway']);
  assert.equal(page.posts.length, 0);
});

test('page: Create new anyway posts the feature with the duplicate check and opens it', async () => {
  const page = loadPage(SIMILAR);
  await type(page, 'Dark mode', 'Make it dark.');
  await page.submit();
  page.$('dupq').children.find((c) => c.id === 'dupreason').value = 'different repo';
  buttons(page)[1].onclick();
  await new Promise((r) => setImmediate(r));
  assert.equal(page.posts.length, 1);
  assert.equal(page.posts[0].url, '/api/features');
  assert.deepEqual(page.posts[0].body, {
    title: 'Dark mode', request: 'Make it dark.',
    checked_for_duplicates: { slugs: ['night-theme'], reason: 'different repo' },
  });
  assert.deepEqual(page.opened, ['created-slug']);
});

test('page: Open goes to the similar feature and posts nothing', async () => {
  const page = loadPage(SIMILAR);
  await type(page, 'Dark mode');
  await page.submit();
  buttons(page)[0].onclick();
  assert.deepEqual(page.opened, ['night-theme']);
  assert.equal(page.posts.length, 0);
});

test('page: with no similar feature Create posts at once, without a duplicate check', async () => {
  const page = loadPage([]);
  await type(page, 'Dark mode', 'Make it dark.');
  await page.submit();
  await new Promise((r) => setImmediate(r));
  assert.equal(page.$('dupq').hidden, true);
  assert.deepEqual(page.posts.map((p) => p.body), [{ title: 'Dark mode', request: 'Make it dark.' }]);
});

test('page: a submit while the 300 ms similar fetch is still pending still asks the question', async () => {
  const page = loadPage(SIMILAR);
  page.$('nt').value = 'Dark mode';
  page.$('nt').listeners.input();
  assert.equal(page.timers.length, 1);
  await page.submit();
  assert.equal(page.$('dupq').hidden, false);
  assert.equal(page.posts.length, 0);
});
