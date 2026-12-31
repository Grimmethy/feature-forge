// When the checklist cannot be drawn the pane says so instead of staying empty (friction 2256). The openFile source is cut out of web/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('async function openFile(path)');
const end = html.indexOf('// Searches run on the server');
assert.ok(start > 0 && end > start, 'openFile is in index.html');
const source = html.slice(start, end);

async function run({ draw, rows = [] }) {
  const view = { innerHTML: '', insertAdjacentHTML(where, h) { this.innerHTML = where === 'afterbegin' ? h + this.innerHTML : this.innerHTML + h; } };
  const els = new Proxy({ view }, { get: (t, k) => t[k] || (t[k] = { textContent: '', className: '', style: {}, innerHTML: '' }) });
  const sandbox = {
    cur: 'alpha', curPath: '', openSeq: 0, msItems: [], msDraw() {}, taskStates: {}, $: (id) => els[id], clearMain() {}, toast() {}, loadLibrary: async () => {}, wireChecklistAdd() {},
    post: async () => ({ states: {} }), api: async (u) => (u.endsWith('/checklist') ? rows : { }),
    drawChecklist: (items) => { view.innerHTML = draw(items); }, checklistAddForm: () => '<form id="f"></form>', esc: (x) => String(x),
    document: { querySelectorAll: () => [] }, priorArtView: { summaryHtml: () => '' },
  };
  vm.createContext(sandbox);
  vm.runInContext(source + '; this.openFile = openFile;', sandbox);
  await sandbox.openFile('checklist.md');
  return view.innerHTML;
}

test('a checklist that draws shows its rows and the add form', async () => {
  const out = await run({ draw: (items) => items.map((i) => `<div>${i.id}</div>`).join(''), rows: [{ id: 'FF-6' }, { id: 'FF-6' }] });
  assert.match(out, /<div>FF-6<\/div><div>FF-6<\/div><form id="f">/);
});

test('a drawing error shows an error line, not an empty pane', async () => {
  const out = await run({ draw: () => { throw new Error('boom'); } });
  assert.match(out, /The checklist could not be drawn: boom/);
  assert.match(out, /class="warn"/);
});
