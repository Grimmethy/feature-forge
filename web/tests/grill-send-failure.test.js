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
  const sandbox = {
    $: el,
    G: { slug: 'f', sid: 'sid1' },
    gadd(cls, text) {
      const b = { cls, text, remove() { bubbles.splice(bubbles.indexOf(b), 1); } };
      bubbles.push(b);
      return b;
    },
    gstream: async () => streamResult,
  };
  el('gtext').value = 'hello';
  vm.createContext(sandbox);
  vm.runInContext(handler, sandbox);
  return { send: () => el('gsend').onclick(), els, bubbles, me: () => bubbles.filter((b) => b.cls === 'me') };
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
