// The Grill panel's Save to interview: a failure message appears only when the save request fails. The handler source is cut out of
// web/index.html and run with fakes, so the real code is what is tested.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf("$('gsave').onclick=");
const end = html.indexOf("$('gend').onclick=");
assert.ok(start > 0 && end > start, 'the gsave handler is in index.html');
const source = html.slice(start, end);

function run({ post, loadLibrary, openFeature, dropGrillDuringRefresh }) {
  const msgs = [];
  const handlers = {};
  const sandbox = {
    G: { sid: 's1', slug: 'alpha' }, cur: 'alpha', gUnsaved: true,
    $: (id) => ({ set onclick(fn) { handlers[id] = fn; } }),
    gadd: (kind, text) => msgs.push(text),
    post, openFeature,
    loadLibrary: async () => { await loadLibrary(); if (dropGrillDuringRefresh) sandbox.G = null; },
  };
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return { msgs, sandbox, click: () => handlers.gsave() };
}

test('a good save while the panel state is reset during the page refresh shows no Save failed', async () => {
  const opened = [];
  const t = run({ post: async () => ({ words: 12, path: 'features/alpha/interview.md' }), loadLibrary: async () => {}, openFeature: async (...a) => opened.push(a), dropGrillDuringRefresh: true });
  await t.click();
  assert.deepEqual(t.msgs, ['Saved 12 words to features/alpha/interview.md']);
  assert.deepEqual(opened, [['alpha', 'interview.md']]);
});

test('a failed save request says Save failed with the reason', async () => {
  const t = run({ post: async () => { throw new Error('HTTP 500'); }, loadLibrary: async () => {}, openFeature: async () => {} });
  await t.click();
  assert.deepEqual(t.msgs, ['Save failed: HTTP 500']);
});

test('a good save whose page refresh fails says the save worked and the refresh failed', async () => {
  const t = run({ post: async () => ({ words: 3, path: 'p' }), loadLibrary: async () => { throw new Error('offline'); }, openFeature: async () => {} });
  await t.click();
  assert.equal(t.msgs.length, 2);
  assert.match(t.msgs[1], /^Saved, but the page could not refresh: offline$/);
});
