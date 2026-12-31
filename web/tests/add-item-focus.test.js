// After Add item only the checklist list is redrawn: the add form keeps its nodes, Title takes focus, and a refused or failed submit writes its reason under the button and keeps the typed text (friction 2470).
// The handler source is cut out of web/index.html and run with fakes. No live server.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('function wireChecklistAdd()');
const end = html.indexOf('function checklistHtml(');
assert.ok(start > 0 && end > start, 'wireChecklistAdd is in index.html');
const source = html.slice(start, end);

function makeForm(title, body) {
  const btn = { disabled: false, textContent: 'Add item' };
  return {
    btn,
    elements: {
      title: { value: title, focused: false, focus() { this.focused = true; } },
      body: { value: body },
      deps: { value: '' },
      premium: { checked: false },
    },
    querySelector: () => btn,
    onsubmit: null,
  };
}

// Builds the page pieces the handler reads, then wires the handler onto the form.
function setup({ title = 'Item A', body = 'body A', fetchImpl, apiImpl }) {
  const f = makeForm(title, body);
  const els = {
    'add-item-error': { textContent: '' },
    'add-item-success': { textContent: '' },
    msbox: { innerHTML: '' },
    ckrows: { innerHTML: '' },
  };
  const calls = { openFile: 0, api: 0 };
  const sandbox = {
    cur: 'alpha',
    $: (id) => (id === 'checklist-add-form' ? f : els[id]),
    fetch: fetchImpl,
    api: async (u) => { calls.api++; return apiImpl(u); },
    openFile: async () => { calls.openFile++; },
    milestoneFilter: { options: () => [{ key: 'all' }], barHtml: () => '', filter: (items) => items },
    checklistHtml: (items) => items.map((i) => i.id).join(','),
    esc: (x) => String(x),
    encodeURIComponent, JSON, Error,
  };
  vm.createContext(sandbox);
  vm.runInContext(source + '; wireChecklistAdd();', sandbox);
  return { f, els, calls, submit: () => f.onsubmit({ preventDefault() {} }) };
}

const ok201 = (id) => async () => ({ ok: true, status: 201, statusText: 'Created', text: async () => JSON.stringify({ id }) });
const rowsOk = async () => [{ id: 'FF-1' }, { id: 'FF-9' }];

test('a saved item clears the fields in place, focuses Title, redraws only the list and never calls openFile', async () => {
  const s = setup({ fetchImpl: ok201('FF-9'), apiImpl: rowsOk });
  const formBefore = s.f;
  await s.submit();
  assert.strictEqual(s.f, formBefore, 'same form node');
  assert.strictEqual(s.f.elements.title.value, '');
  assert.strictEqual(s.f.elements.body.value, '');
  assert.strictEqual(s.f.elements.title.focused, true);
  assert.strictEqual(s.els.ckrows.innerHTML, 'FF-1,FF-9');
  assert.strictEqual(s.calls.openFile, 0);
  assert.strictEqual(s.els['add-item-success'].textContent, 'Added FF-9');
});

test('a server refusal writes its error under the button and keeps the typed text', async () => {
  const s = setup({
    fetchImpl: async () => ({ ok: false, status: 409, statusText: 'Conflict', text: async () => JSON.stringify({ error: 'Filed: this entry is locked' }) }),
    apiImpl: rowsOk,
  });
  await s.submit();
  assert.strictEqual(s.els['add-item-error'].textContent, 'Filed: this entry is locked');
  assert.strictEqual(s.f.elements.title.value, 'Item A');
  assert.strictEqual(s.f.elements.body.value, 'body A');
  assert.strictEqual(s.calls.api, 0, 'nothing is redrawn after a refusal');
});

test('a non-2xx response with an empty body writes Not saved: <status> and keeps the text', async () => {
  const s = setup({
    fetchImpl: async () => ({ ok: false, status: 503, statusText: 'Service Unavailable', text: async () => '' }),
    apiImpl: rowsOk,
  });
  await s.submit();
  assert.strictEqual(s.els['add-item-error'].textContent, 'Not saved: 503');
  assert.strictEqual(s.f.elements.title.value, 'Item A');
  assert.strictEqual(s.f.elements.body.value, 'body A');
});

test('a network failure writes Not saved: network error and keeps the text', async () => {
  const s = setup({
    fetchImpl: async () => { throw new TypeError('fetch failed'); },
    apiImpl: rowsOk,
  });
  await s.submit();
  assert.strictEqual(s.els['add-item-error'].textContent, 'Not saved: network error');
  assert.strictEqual(s.f.elements.title.value, 'Item A');
  assert.strictEqual(s.f.elements.body.value, 'body A');
});

test('the error line is cleared on the next submit', async () => {
  let fail = true;
  const s = setup({
    fetchImpl: async () => (fail
      ? { ok: false, status: 500, statusText: 'Internal', text: async () => '' }
      : { ok: true, status: 201, statusText: 'Created', text: async () => JSON.stringify({ id: 'FF-9' }) }),
    apiImpl: rowsOk,
  });
  await s.submit();
  assert.strictEqual(s.els['add-item-error'].textContent, 'Not saved: 500');
  fail = false;
  await s.submit();
  assert.strictEqual(s.els['add-item-error'].textContent, '');
});

test('a save whose list cannot be redrawn says so on the error line and still reports the save', async () => {
  const s = setup({
    fetchImpl: ok201('FF-9'),
    apiImpl: async () => { throw new Error('boom'); },
  });
  await s.submit();
  assert.strictEqual(s.els['add-item-success'].textContent, 'Added FF-9');
  assert.strictEqual(s.els['add-item-error'].textContent, 'Saved, but the list could not be redrawn: boom');
});

test('while the request is pending the button reads Saving... and is disabled, then is restored', async () => {
  let release;
  const gate = new Promise((r) => { release = r; });
  const s = setup({
    fetchImpl: async () => { await gate; return { ok: true, status: 201, statusText: 'Created', text: async () => JSON.stringify({ id: 'FF-10' }) }; },
    apiImpl: rowsOk,
  });
  const pending = s.submit();
  assert.strictEqual(s.f.btn.disabled, true);
  assert.strictEqual(s.f.btn.textContent, 'Saving...');
  release();
  await pending;
  assert.strictEqual(s.f.btn.disabled, false);
  assert.strictEqual(s.f.btn.textContent, 'Add item');
});
