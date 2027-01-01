// Unpin: the local pin state changes only after the server confirms the unpin.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const src = html.slice(html.indexOf('let pinnedSlugs'), html.indexOf('function renderList(){'));

const flush = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };

function harness(respond) {
  const ids = {};
  const $ = (id) => (ids[id] || (ids[id] = { id, textContent: '', className: '', style: { display: 'none' } }));
  const listeners = [];
  const calls = [];
  const ctx = {
    $,
    document: { addEventListener: (t, fn) => listeners.push(fn) },
    fetch: async (url, opts) => { calls.push({ url, opts }); return respond(); },
    api: async () => ({ pins: { cherry: { position: 0 } } }),
    order: [], esc: String, features: [], rankSync: null,
  };
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  vm.runInContext('pinnedSlugs.add("cherry");pinPlaces.set("cherry",0)', ctx);
  const removed = [];
  const b = {
    dataset: { pin: 'cherry' }, textContent: '📌 Pinned', title: 'Unpin',
    classList: { remove: (c) => removed.push(c) },
    closest(sel) { return sel === '[data-pin]' ? this : null; },
  };
  const click = () => { for (const fn of listeners) fn({ target: b, preventDefault() {} }); };
  return { ctx, calls, b, removed, $, click, pinned: () => vm.runInContext('[...pinnedSlugs].join()', ctx) };
}

test('a 200 from unpin removes the slug and resets the button', async () => {
  const h = harness(() => ({ ok: true, json: async () => ({ unpinned: true }) }));
  h.click();
  await flush();
  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0].url, '/api/pins/cherry/unpin');
  assert.equal(h.calls[0].opts.method, 'POST');
  assert.equal(h.pinned(), '');
  assert.equal(h.b.textContent, '📍');
  assert.deepEqual(h.removed, ['on']);
});

test('a 404 from unpin keeps the slug and the button, and shows the server error', async () => {
  const h = harness(() => ({ ok: false, status: 404, json: async () => ({ error: 'no pin for cherry' }) }));
  h.click();
  await flush();
  assert.equal(h.pinned(), 'cherry');
  assert.equal(h.b.textContent, '📌 Pinned');
  assert.deepEqual(h.removed, []);
  assert.equal(h.$('pinsStatus').textContent, 'no pin for cherry');
});

test('a 500 from unpin with no JSON body keeps the slug and the button, and shows the status', async () => {
  const h = harness(() => ({ ok: false, status: 500, json: async () => { throw new Error('not json'); } }));
  h.click();
  await flush();
  assert.equal(h.pinned(), 'cherry');
  assert.deepEqual(h.removed, []);
  assert.equal(h.$('pinsStatus').textContent, 'Unpin failed (status 500)');
});

test('a network failure on unpin keeps the slug and the button, and writes to pinsStatus', async () => {
  const h = harness(() => { throw new Error('network down'); });
  h.click();
  await flush();
  assert.equal(h.pinned(), 'cherry');
  assert.equal(h.b.textContent, '📌 Pinned');
  assert.deepEqual(h.removed, []);
  assert.match(h.$('pinsStatus').textContent, /Unpin failed: network down/);
});
