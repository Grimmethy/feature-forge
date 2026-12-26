// Tests for the checklist.md branch of openFile in web/index.html: the sync step, the checklist
// draw with its add form, the error line, and the early return. Every api/post call is a fake;
// the only file read is web/index.html. The mutation tests apply one change at a time to the
// sliced openFile source and check that at least one behaviour test then fails.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'web', 'index.html'), 'utf8');
const start = html.indexOf('async function openFile(path)');
const end = html.indexOf('// Searches run on the server');
assert.ok(start > 0 && end > start, 'openFile is in index.html');
const source = html.slice(start, end);

const ROWS = [{ id: 'FF-6' }, { id: 'FF-6' }];

async function runOpenFile(src, o = {}) {
  const view = { innerHTML: '', insertAdjacentHTML(where, h) { this.innerHTML += h; } };
  const els = new Proxy({ view }, { get: (t, k) => t[k] || (t[k] = { textContent: '', className: '', style: {}, innerHTML: '' }) });
  const calls = [];
  const toasts = [];
  let wired = 0;
  const sandbox = {
    cur: 'alpha', curPath: '', taskStates: { stale: true },
    $: (id) => els[id],
    clearMain() {},
    toast: (m) => { toasts.push(m); },
    loadLibrary: async () => {},
    wireChecklistAdd() { wired++; },
    post: async (u) => {
      calls.push(u);
      if (o.syncError) throw o.syncError;
      return o.sync || { states: {}, ticked: [] };
    },
    api: async (u) => {
      calls.push(u);
      if (u.endsWith('/checklist')) { if (o.checklistError) throw o.checklistError; return ROWS; }
      if (u.includes('/render?')) return { html: 'RENDERED' };
      return {};
    },
    drawChecklist: (items) => { view.innerHTML = items.map((i) => `<div>${i.id}</div>`).join(''); },
    checklistAddForm: () => '<form id="f"></form>',
    esc: (x) => String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'),
    document: { querySelectorAll: () => [] },
    priorArtView: { summaryHtml: () => '', panelHtml: () => '' },
    showPanel() {}, watchSearches() {},
  };
  vm.createContext(sandbox);
  vm.runInContext(src + '; this.openFile = openFile;', sandbox);
  await sandbox.openFile('checklist.md');
  await new Promise((r) => setImmediate(r));
  return { view: view.innerHTML, calls, toasts, wired, state: sandbox.taskStates };
}

// Each check throws when the openFile source it is given does not behave as the spec requires.
const checks = {
  drawsRowsThenAddForm: async (src) => {
    const r = await runOpenFile(src);
    assert.ok(r.view.startsWith('<div>FF-6</div><div>FF-6</div><form id="f"></form>'), r.view);
  },
  wiresAddFormAfterDraw: async (src) => {
    const r = await runOpenFile(src);
    assert.equal(r.wired, 1);
  },
  noToastWhenNothingTicked: async (src) => {
    const r = await runOpenFile(src, { sync: { states: {}, ticked: [] } });
    assert.deepEqual(r.toasts, []);
  },
  toastNamesTickedItems: async (src) => {
    const r = await runOpenFile(src, { sync: { states: {}, ticked: ['FF-1', 'FF-2'] } });
    assert.deepEqual(r.toasts, ['Merged: FF-1, FF-2']);
  },
  syncResultSetsTaskStates: async (src) => {
    const r = await runOpenFile(src, { sync: { states: { 'FF-1': 'done' }, ticked: [] } });
    assert.deepEqual(r.state, { 'FF-1': 'done' });
  },
  syncFailureResetsStatesAndStillDraws: async (src) => {
    const r = await runOpenFile(src, { syncError: new Error('sync down') });
    assert.deepEqual(r.state, {});
    assert.ok(r.view.includes('<div>FF-6</div>'), r.view);
  },
  checklistErrorShowsWarnLine: async (src) => {
    const r = await runOpenFile(src, { checklistError: new Error('boom') });
    assert.ok(r.view.includes('<p class="warn">The checklist could not be drawn: boom.'), r.view);
  },
  checklistErrorMessageIsEscaped: async (src) => {
    const r = await runOpenFile(src, { checklistError: new Error('<b>x</b>') });
    assert.ok(r.view.includes('&lt;b&gt;x&lt;/b&gt;'), r.view);
    assert.ok(!r.view.includes('<b>x</b>'), r.view);
  },
  checklistBranchReturnsBeforeRender: async (src) => {
    const r = await runOpenFile(src);
    assert.ok(r.calls.some((u) => u.endsWith('/prior-art')), 'prior-art is requested');
    assert.ok(!r.calls.some((u) => u.includes('/render?')), 'no render request is made');
    assert.ok(!r.view.includes('RENDERED'), r.view);
  },
};

// Each mutant is [anchor text in openFile, replacement]. The anchor must occur exactly once.
const mutants = {
  ticksToastGuardRemoved: ['if(r.ticked&&r.ticked.length){', 'if(true){'],
  taskStatesResetRemoved: ['catch(e){taskStates={}}', 'catch(e){}'],
  warnParagraphDropped: ['<p class="warn">The checklist', '<p>The checklist'],
  returnRemoved: ['.catch(()=>{});return}', '.catch(()=>{})}'],
  addFormInsertDropped: ["$('view').insertAdjacentHTML('beforeend',checklistAddForm());", ''],
  wireCallDropped: ['wireChecklistAdd()}', '}'],
};

function mutate(src, find, replace) {
  const n = src.split(find).length - 1;
  assert.equal(n, 1, `anchor must occur exactly once in openFile: ${find}`);
  return src.replace(find, () => replace);
}

async function firstFailingCheck(src) {
  for (const name of Object.keys(checks)) {
    try { await checks[name](src); } catch (e) { return name; }
  }
  return null;
}

for (const name of Object.keys(checks)) {
  test(`checklist branch: ${name}`, () => checks[name](source));
}

for (const [name, [find, replace]] of Object.entries(mutants)) {
  test(`mutant ${name} is caught by at least one check`, async () => {
    const mutated = mutate(source, find, replace);
    new vm.Script(mutated);
    const caught = await firstFailingCheck(mutated);
    assert.ok(caught, `no check failed when ${name} was applied`);
  });
}
