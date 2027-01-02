// Pin form: the pin button opens an in-card form; Save POSTs the pin, then saves the order.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const src = html.slice(html.indexOf('let pinnedSlugs'), html.indexOf('function renderList(){'));

test('index.html has exactly one pinsStatus element, and it has role="status"', () => {
  const count = html.split('id="pinsStatus"').length - 1;
  assert.equal(count, 1);
  const at = html.indexOf('id="pinsStatus"');
  const tag = html.slice(html.lastIndexOf('<', at), html.indexOf('>', at) + 1);
  assert.ok(tag.includes('role="status"'), tag);
});

function el(o) {
  return Object.assign({
    id: '', value: '', textContent: '', hidden: true, dataset: {}, parent: null, children: [],
    match: () => false,
    appendChild(c) { c.parent = this; this.children.push(c); return c; },
    closest(sel) { let n = this; while (n) { if (n.match(sel)) return n; n = n.parent; } return null; },
  }, o);
}

function harness(respond) {
  const ids = {};
  const $ = (id) => (ids[id] || (ids[id] = el({ id })));
  const listeners = [];
  const calls = { fetch: [], saveOrder: [], toast: [] };
  const ctx = {
    $,
    document: { addEventListener: (t, fn) => listeners.push(fn) },
    fetch: async (url, opts) => {
      calls.fetch.push({ url, opts });
      return respond ? respond() : { ok: true, json: async () => ({}) };
    },
    prompt: () => { throw new Error('window.prompt must not be called'); },
    toast: (m) => calls.toast.push(m),
    saveOrder: async (next) => { calls.saveOrder.push(next); },
    order: [],
    api: async () => ({}),
  };
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  const click = async (target) => {
    for (const fn of listeners) {
      const r = fn({ target, preventDefault() {} });
      if (r && r.then) await r;
    }
  };
  const card = el({ match: (s) => s === '.card' });
  const pinBtn = (slug) => {
    const b = el({ dataset: { pin: slug }, match: (s) => s === '[data-pin]' });
    card.appendChild(b);
    return b;
  };
  return { ctx, calls, click, card, pinBtn, $, run: (code) => vm.runInContext(code, ctx) };
}

test('the page has the pin form with its controls and no native prompt on the pin path', () => {
  const at = html.indexOf('id="pinForm"');
  assert.ok(at > 0, 'pinForm markup exists');
  const block = html.slice(at, at + 800);
  for (const id of ['pfPlace', 'pfNote', 'pfTaken', 'pfErr', 'pfSave', 'pfCancel']) {
    assert.ok(block.includes(`id="${id}"`), id);
  }
  assert.doesNotMatch(src, /prompt\(/);
});

test('pin click on an unpinned card opens the form in that card and sends no request', async () => {
  const h = harness();
  h.run('pinPlaces.set("apple",0)');
  const b = h.pinBtn('cherry');
  await h.click(b);
  const f = h.$('pinForm');
  assert.equal(f.parent, h.card);
  assert.equal(f.hidden, false);
  assert.equal(f.dataset.slug, 'cherry');
  assert.equal(h.$('pfTaken').textContent, 'Taken places: 1');
  assert.equal(h.calls.fetch.length, 0);
});

test('Save refuses a taken place or a place below 1 in the form, with no request', async () => {
  const h = harness();
  h.run('pinPlaces.set("apple",0)');
  await h.click(h.pinBtn('cherry'));
  h.$('pfPlace').value = '1';
  await h.click(h.$('pfSave'));
  assert.match(h.$('pfErr').textContent, /already taken/);
  h.$('pfPlace').value = '0';
  await h.click(h.$('pfSave'));
  assert.match(h.$('pfErr').textContent, /1 or more/);
  assert.equal(h.calls.fetch.length, 0);
  assert.equal(h.$('pinForm').hidden, false);
});

test('a 400 from POST /api/pins keeps the form open and shows its error text', async () => {
  const h = harness(() => ({ ok: false, json: async () => ({ error: 'position 2 already held by apple' }) }));
  h.run('pinPlaces.set("apple",1)');
  await h.click(h.pinBtn('cherry'));
  h.$('pfPlace').value = '3';
  await h.click(h.$('pfSave'));
  assert.equal(h.calls.fetch.length, 1);
  assert.equal(h.$('pfErr').textContent, 'position 2 already held by apple');
  assert.equal(h.$('pinForm').hidden, false);
  assert.equal(h.calls.saveOrder.length, 0);
});

test('a rejected fetch keeps the form open and shows its message', async () => {
  const h = harness(() => { throw new Error('network down'); });
  await h.click(h.pinBtn('cherry'));
  h.$('pfPlace').value = '2';
  await h.click(h.$('pfSave'));
  assert.match(h.$('pfErr').textContent, /network down/);
  assert.equal(h.$('pinForm').hidden, false);
  assert.equal(h.calls.saveOrder.length, 0);
});

test('Save with a 201 posts the pin with position minus 1 and the note, then saves the order, and closes the form', async () => {
  const h = harness();
  h.ctx.order = ['apple', 'pear'];
  await h.click(h.pinBtn('cherry'));
  h.$('pfPlace').value = '2';
  h.$('pfNote').value = 'hold for Q3';
  await h.click(h.$('pfSave'));
  assert.equal(h.calls.fetch.length, 1);
  assert.equal(h.calls.fetch[0].url, '/api/pins');
  const body = JSON.parse(h.calls.fetch[0].opts.body);
  assert.equal(body.slug, 'cherry');
  assert.equal(body.position, 1);
  assert.equal(body.note, 'hold for Q3');
  assert.deepEqual(h.calls.saveOrder[0], ['apple', 'cherry', 'pear']);
  assert.equal(h.$('pinForm').hidden, true);
});

test('Cancel closes the form and sends nothing', async () => {
  const h = harness();
  await h.click(h.pinBtn('cherry'));
  await h.click(h.$('pfCancel'));
  assert.equal(h.$('pinForm').hidden, true);
  assert.equal(h.calls.fetch.length, 0);
});

// The page's general click handler opens the feature of the card that was tapped. The pin and its form sit inside that card.
function tapOpens(inner) {
  const at = html.indexOf("document.addEventListener('click',async ev=>{");
  const handler = html.slice(at, html.indexOf('\n});', at) + 4);
  const opened = [];
  const card = { dataset: { s: 'cherry' }, matches: () => false, classList: { contains: (c) => c === 'card' } };
  const target = { closest: (sel) => { const list = sel.split(','); if (inner && list.includes(inner)) return {}; return list.includes('[data-s]') ? card : null; } };
  let run = null;
  vm.runInNewContext(handler, { document: { addEventListener: (t, fn) => { run = fn; } }, openFeature: async (s) => opened.push(s), toast: () => {} });
  return run({ target, preventDefault() {} }).then(() => opened);
}

test('a tap on the pin or inside its form does not open the feature; a tap on the rest of the card does', async () => {
  assert.deepEqual(await tapOpens('[data-pin]'), []);
  assert.deepEqual(await tapOpens('#pinForm'), []);
  assert.deepEqual(await tapOpens(null), ['cherry']);
});

// The list load (loadLibrary) together with the pin code, with a fake api and a renderList that notes which pins it was drawn with.
function listPage(apiOf) {
  const at = html.indexOf('async function loadLibrary(){');
  const load = html.slice(at, html.indexOf('loadRankChanges()}', at) + 'loadRankChanges()}'.length);
  const ids = {}, drawn = [], listeners = [], sent = [];
  const $ = (id) => (ids[id] || (ids[id] = el({ id, style: { display: 'none' } })));
  const ctx = { $, esc: String, features: [], order: [], rankSync: null, api: async (url) => apiOf(url), fetch: async (url) => { sent.push(url); return { ok: true }; },
    renderFilters() {}, renderRankSync() {}, loadRankChanges() {}, document: { addEventListener: (t, fn) => listeners.push(fn) } };
  vm.createContext(ctx);
  vm.runInContext(src + load, ctx);
  ctx.renderList = () => drawn.push(vm.runInContext('[...pinnedSlugs].join()', ctx));
  const tapPin = (slug) => {
    const card = el({}), b = el({ dataset: { pin: slug }, classList: { remove() {} }, match: (s) => s === '[data-pin]' || s === '.card' });
    card.appendChild(b);
    for (const fn of listeners) fn({ target: b, preventDefault() {} });
  };
  return { ctx, $, drawn, sent, tapPin, load: () => vm.runInContext('loadLibrary()', ctx) };
}
const PINS = { apple: { slug: 'apple', position: 4 }, pear: { slug: 'pear', position: 0 } };
const answers = (pins) => (url) => { if (url !== '/api/pins') return url === '/api/features' ? [] : { order: [] }; return pins(); };

test('the list is drawn with the pins that are set, and the form names their places', async () => {
  const p = listPage(answers(() => ({ unreadable: false, pins: PINS })));
  await p.load();
  assert.deepEqual(p.drawn, ['apple,pear']);
  assert.equal(p.$('pinsStatus').style.display, 'none');
  p.tapPin('cherry');
  assert.equal(p.$('pfTaken').textContent, 'Taken places: 1, 5');
});

test('a tap on a set pin removes it and frees its place', async () => {
  const p = listPage(answers(() => ({ unreadable: false, pins: PINS })));
  await p.load();
  p.tapPin('apple');
  assert.deepEqual(p.sent, ['/api/pins/apple/unpin']);
  p.tapPin('cherry');
  assert.equal(p.$('pfTaken').textContent, 'Taken places: 1');
});

test('pins that cannot be read: a visible line, the known pins stay, the form does not say none; the next good read clears it', async () => {
  let pins = () => ({ unreadable: false, pins: PINS });
  const p = listPage(answers(() => pins()));
  await p.load();
  for (const bad of [() => { throw new Error('500'); }, () => ({ unreadable: true, pins: {} })]) {
    pins = bad;
    await p.load();
    assert.equal(p.$('pinsStatus').style.display, '');
    assert.match(p.$('pinsStatus').textContent, /Pins unreadable/);
    assert.equal(p.drawn.pop(), 'apple,pear');
    p.tapPin('cherry');
    assert.match(p.$('pfTaken').textContent, /not known/);
    pins = () => ({ unreadable: false, pins: PINS });
    await p.load();
    assert.equal(p.$('pinsStatus').style.display, 'none');
  }
});
