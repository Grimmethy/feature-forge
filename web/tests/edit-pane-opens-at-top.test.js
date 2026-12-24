// Edit on a long file opens the raw editor at line 1 with the caret at offset 0, not scrolled to the middle. The startEdit source is cut out of web/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('async function startEdit(){');
const end = html.indexOf('async function save(){');
assert.ok(start > 0 && end > start, 'startEdit is in index.html');
const source = html.slice(start, end);

// Generated fixture, not owner content: 400 numbered lines.
const LONG = Array.from({ length: 400 }, (_, i) => `line ${i + 1}`).join('\n');

// Models a textarea: assigning value puts the caret at the end and leaves the view scrolled to the middle.
function makeEdit() {
  const el = { _v: '', scrollTop: 0, selectionStart: 0, selectionEnd: 0, style: {} };
  Object.defineProperty(el, 'value', {
    get() { return this._v; },
    set(v) { this._v = v; this.selectionStart = v.length; this.selectionEnd = v.length; this.scrollTop = 500; },
  });
  el.setSelectionRange = function (a, b) { this.selectionStart = a; this.selectionEnd = b; };
  return el;
}

async function run() {
  const els = { edit: makeEdit(), view: { style: {} }, bView: { style: {} }, bEdit: { style: {} }, bSave: { style: {} } };
  const sandbox = {
    cur: 'alpha',
    curPath: 'request.md',
    api: async () => ({ text: LONG }),
    $: (id) => els[id] || (els[id] = { style: {} }),
  };
  vm.createContext(sandbox);
  vm.runInContext(source + '; this.startEdit = startEdit;', sandbox);
  await sandbox.startEdit();
  return els.edit;
}

test('Edit on a long file opens the editor with the whole text loaded', async () => {
  const ed = await run();
  assert.equal(ed.value, LONG);
  assert.ok(ed.value.split('\n').length > 300);
});

test('Edit on a long file shows line 1: scroll position 0', async () => {
  const ed = await run();
  assert.equal(ed.scrollTop, 0);
});

test('Edit on a long file puts the caret at offset 0', async () => {
  const ed = await run();
  assert.equal(ed.selectionStart, 0);
  assert.equal(ed.selectionEnd, 0);
});
