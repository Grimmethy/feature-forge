// The one Retry button in the Grill reply area: one after a refused Send (409), one after reopening a failed session, none for a session that is not failed.
// The reply code is cut out of web/index.html and run in vm with fakes, so the real code is what is tested.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('async function gReopen(');
const end = html.indexOf('/* ---- proposal review', start);
assert.ok(start > 0 && end > start, 'the grill reply code is in index.html');
const source = html.slice(start, end);

function el() {
  return { style: {}, dataset: {}, parentElement: { style: {} }, innerHTML: '', textContent: '', className: '', value: '', disabled: false, scrollTop: 0,
    setAttribute() {}, addEventListener() {}, appendChild() {}, before() {}, click() {}, closest() { return null; }, remove() {} };
}

function env(overrides) {
  const made = [];
  const sandbox = Object.assign({
    $: () => el(),
    gadd: (kind, text) => ({ kind, text, appendChild() {} }),
    document: { createElement: (tag) => { const b = { tag, textContent: '', removed: false, remove() { this.removed = true; } }; made.push(b); return b; } },
    gShowModel() {}, renderModelLabel: () => ({ label: '' }),
    G: null, gUnsaved: false, gEnding: false, gNode: 'feature', cur: 'feat',
    api: async () => ({}), post: async () => ({}),
    fetch: async () => ({ ok: true }),
  }, overrides);
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return {
    sandbox,
    retryButtons: () => made.filter((b) => b.tag === 'button' && b.textContent === 'Retry' && !b.removed).length,
    liveRetry: () => made.find((b) => b.tag === 'button' && b.textContent === 'Retry' && !b.removed),
  };
}

test('a refused Send (409) leaves exactly one Retry button', async () => {
  const t = env({ fetch: async () => ({ ok: false, status: 409, json: async () => ({ error: 'busy' }) }) });
  t.sandbox.G = { sid: 's1', slug: 'feat', info: null };
  const ok = await t.sandbox.gstream('/api/grill/feat/s1/message', { message: 'x' });
  assert.equal(ok, false);
  assert.equal(t.retryButtons(), 1);
});

test('reopening a failed session leaves exactly one Retry button', async () => {
  const t = env({ api: async () => ({ meta: { id: 's1', node: 'feature', failed: { last_round: 2 } }, transcript: [] }) });
  await t.sandbox.gReopen('s1', { disabled: false });
  assert.equal(t.retryButtons(), 1);
});

test('reopening a session that is not failed shows no Retry button', async () => {
  const t = env({ api: async () => ({ meta: { id: 's1', node: 'feature' }, transcript: [] }) });
  await t.sandbox.gReopen('s1', { disabled: false });
  assert.equal(t.retryButtons(), 0);
});

test('calling gDrawRetry twice still leaves one Retry button', () => {
  const t = env({});
  t.sandbox.gDrawRetry('s1');
  t.sandbox.gDrawRetry('s1');
  assert.equal(t.retryButtons(), 1);
});

test('clicking the drawn Retry button calls gRetry, which posts to the retry route', async () => {
  const posts = [];
  const t = env({ post: async (url) => { posts.push(url); return { round: 3 }; } });
  t.sandbox.gDrawRetry('s1');
  const btn = t.liveRetry();
  assert.ok(btn, 'a Retry button was drawn');
  await btn.onclick();
  assert.deepEqual(posts, ['/api/grill/sessions/s1/retry']);
  assert.equal(t.retryButtons(), 0);
});

test('a killed session draws one Retry button that retries that session', async () => {
  const posts = [];
  const t = env({ post: async (url) => { posts.push(url); return { round: 1 }; } });
  t.sandbox.gKilled({ session_id: 's1', message: 'stopped' });
  assert.equal(t.retryButtons(), 1);
  const btn = t.liveRetry();
  await btn.onclick();
  assert.deepEqual(posts, ['/api/grill/sessions/s1/retry']);
});
