// Two items added back to back each save with their own title and body, and the Title input never holds the other item's body (friction 2470).
// The handler is cut out of web/index.html and run with a fake fetch. No live server, no timers.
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

test('item A then item B back to back: each request has its own title and body, and Title does not hold A body', async () => {
  const t0 = Date.now();
  const form = {
    btn: { disabled: false, textContent: 'Add item' },
    elements: {
      title: { value: 'Title A', focused: false, focus() { this.focused = true; } },
      body: { value: 'body A' },
      deps: { value: '' },
      premium: { checked: false },
    },
    querySelector() { return this.btn; },
    onsubmit: null,
  };
  const els = { 'add-item-error': { textContent: '' }, 'add-item-success': { textContent: '' }, msbox: { innerHTML: '' }, ckrows: { innerHTML: '' } };
  const sent = [];
  const titleSeenAtRequest = [];
  let nextId = 1;
  const sandbox = {
    cur: 'alpha',
    $: (id) => (id === 'checklist-add-form' ? form : els[id]),
    fetch: async (url, opts) => {
      sent.push(JSON.parse(opts.body));
      titleSeenAtRequest.push(form.elements.title.value);
      const id = 'FF-' + nextId++;
      return { ok: true, status: 201, statusText: 'Created', text: async () => JSON.stringify({ id }) };
    },
    api: async () => [{ id: 'FF-1' }],
    openFile: async () => { throw new Error('openFile must not run after an add'); },
    milestoneFilter: { options: () => [{ key: 'all' }], barHtml: () => '', filter: (items) => items },
    checklistHtml: (items) => items.map((i) => i.id).join(','),
    esc: (x) => String(x),
    encodeURIComponent, JSON, Error,
  };
  vm.createContext(sandbox);
  vm.runInContext(source + '; wireChecklistAdd();', sandbox);

  // Item A is submitted and its 201 is awaited.
  await form.onsubmit({ preventDefault() {} });
  assert.strictEqual(sent.length, 1);
  assert.strictEqual(sent[0].title, 'Title A');
  assert.strictEqual(sent[0].body, 'body A');

  // Item B is typed into the same, unchanged form and submitted.
  form.elements.title.value = 'Title B';
  form.elements.body.value = 'body B';
  await form.onsubmit({ preventDefault() {} });

  assert.strictEqual(sent.length, 2);
  assert.strictEqual(sent[1].title, 'Title B');
  assert.strictEqual(sent[1].body, 'body B');
  assert.strictEqual(titleSeenAtRequest[1], 'Title B', 'Title input held item B title, not A body');
  assert.notStrictEqual(titleSeenAtRequest[1], 'body A');
  assert.strictEqual(els['add-item-success'].textContent, 'Added FF-2');
  assert.strictEqual(els['add-item-error'].textContent, '');
  assert.strictEqual(form.elements.title.focused, true);
  assert.strictEqual(form.elements.title.value, '', 'Title is cleared after item B');
  assert.strictEqual(form.elements.body.value, '', 'body is cleared after item B, so it cannot reach the next add');
  assert.ok(Date.now() - t0 < 1000, 'finishes in under 1 s');
});

test('a padded title is sent trimmed, with no surrounding spaces', async () => {
  const sent = [];
  const form = {
    btn: { disabled: false, textContent: 'Add item' },
    elements: {
      title: { value: '  Title C  ', focused: false, focus() { this.focused = true; } },
      body: { value: 'body C' },
      deps: { value: '' },
      premium: { checked: false },
    },
    querySelector() { return this.btn; },
    onsubmit: null,
  };
  const els = { 'add-item-error': { textContent: '' }, 'add-item-success': { textContent: '' }, msbox: { innerHTML: '' }, ckrows: { innerHTML: '' } };
  const sandbox = {
    cur: 'alpha',
    $: (id) => (id === 'checklist-add-form' ? form : els[id]),
    fetch: async (url, opts) => {
      sent.push(JSON.parse(opts.body));
      return { ok: true, status: 201, statusText: 'Created', text: async () => JSON.stringify({ id: 'FF-3' }) };
    },
    api: async () => [{ id: 'FF-3' }],
    openFile: async () => { throw new Error('openFile must not run after an add'); },
    milestoneFilter: { options: () => [{ key: 'all' }], barHtml: () => '', filter: (items) => items },
    checklistHtml: (items) => items.map((i) => i.id).join(','),
    esc: (x) => String(x),
    encodeURIComponent, JSON, Error,
  };
  vm.createContext(sandbox);
  vm.runInContext(source + '; wireChecklistAdd();', sandbox);
  await form.onsubmit({ preventDefault() {} });
  assert.strictEqual(sent.length, 1);
  assert.strictEqual(sent[0].title, 'Title C', 'title is sent trimmed');
});
