// A Grill send that fails must not leave the user's bubble in the transcript. The text stays in the box so it can be sent again.
// The gsend click handler is cut out of web/index.html and run in vm with stubbed $, gadd and gstream.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf("$('gsend').onclick=async()=>{");
const end = html.indexOf("\n$('gtext').addEventListener('keydown'", start);
assert.ok(start > 0 && end > start, 'gsend handler is in index.html');
const handler = html.slice(start, end);

function run(streamResult) {
  const els = {};
  const el = (id) => (els[id] ||= { value: '', disabled: false, onclick: null });
  const bubbles = [];
  const adds = [];
  const streamCalls = [];
  let removes = 0;
  const sandbox = {
    $: el,
    G: { slug: 'f', sid: 'sid1' },
    gadd(cls, text) {
      adds.push({ cls, text });
      const b = { cls, text, remove() { removes++; bubbles.splice(bubbles.indexOf(b), 1); } };
      bubbles.push(b);
      return b;
    },
    gstream: async (url, body) => { streamCalls.push({ url, body }); return streamResult; },
  };
  el('gtext').value = 'hello';
  vm.createContext(sandbox);
  vm.runInContext(handler, sandbox);
  return {
    send: () => el('gsend').onclick(),
    els,
    bubbles,
    me: () => bubbles.filter((b) => b.cls === 'me'),
    adds,
    streamCalls,
    removes: () => removes,
  };
}

test('a failed send leaves no user bubble and keeps the text in the box', async () => {
  const r = run(false);
  await r.send();
  assert.equal(r.me().length, 0);
  assert.equal(r.els.gtext.value, 'hello');
});
test('a successful send shows exactly one user bubble and clears the box', async () => {
  const r = run(true);
  await r.send();
  assert.equal(r.me().length, 1);
  assert.equal(r.me()[0].text, 'hello');
  assert.equal(r.els.gtext.value, '');
});

test('a send streams the typed text exactly once to the session message URL', async () => {
  const r = run(true);
  await r.send();
  assert.equal(r.streamCalls.length, 1);
  assert.equal(r.streamCalls[0].url, '/api/grill/f/sid1/message');
  assert.deepEqual(r.streamCalls[0].body, { message: 'hello' });
});

test('the user bubble is added once, on the me side, with the typed text', async () => {
  const r = run(true);
  await r.send();
  assert.deepEqual(r.adds, [{ cls: 'me', text: 'hello' }]);
});

test('a successful send never removes the user bubble', async () => {
  const r = run(true);
  await r.send();
  assert.equal(r.removes(), 0);
  assert.equal(r.me().length, 1);
});

test('a failed send removes the user bubble exactly once and leaves the box text as typed', async () => {
  const r = run(false);
  await r.send();
  assert.equal(r.removes(), 1);
  assert.equal(r.bubbles.length, 0);
  assert.equal(r.els.gtext.value, 'hello');
});
