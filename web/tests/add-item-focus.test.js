// After Add item the page redraws the form: text typed into the old form meanwhile must reach the new one, and Title must take focus (friction 2470).
// The handler source is cut out of web/index.html and run with fakes.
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

function form(values = {}) {
  const els = { title: { value: values.title || '', focused: false, focus() { this.focused = true; } }, body: { value: values.body || '' }, deps: { value: values.deps || '' }, premium: { checked: false } };
  return { elements: els, querySelector: () => ({ disabled: false }), onsubmit: null };
}

async function run({ typedDuringRedraw, newTitle = '' }) {
  const oldForm = form({ title: 'First', body: 'one' });
  const newForm = form({ title: newTitle });
  const doc = { current: oldForm, err: { textContent: '' }, ok: { textContent: '' } };
  const sandbox = {
    cur: 'alpha',
    $: (id) => (id === 'checklist-add-form' ? doc.current : id === 'add-item-error' ? doc.err : doc.ok),
    fetch: async () => ({ ok: true, text: async () => JSON.stringify({ id: 'FF-9' }) }),
    openFile: async () => { if (typedDuringRedraw) { oldForm.elements.title.value = 'Second'; oldForm.elements.body.value = 'two'; } doc.current = newForm; },
    encodeURIComponent, JSON, Error,
  };
  vm.createContext(sandbox);
  vm.runInContext(source + '; wireChecklistAdd();', sandbox);
  await oldForm.onsubmit({ preventDefault() {} });
  return { oldForm, newForm, doc };
}

test('text typed into the old form while the page redraws reaches the new form and Title has focus', async () => {
  const { newForm } = await run({ typedDuringRedraw: true });
  assert.strictEqual(newForm.elements.title.value, 'Second');
  assert.strictEqual(newForm.elements.body.value, 'two');
  assert.strictEqual(newForm.elements.title.focused, true);
});

test('with nothing typed meanwhile the new form stays empty, Title still takes focus and the success line says Added', async () => {
  const { newForm, doc } = await run({ typedDuringRedraw: false });
  assert.strictEqual(newForm.elements.title.value, '');
  assert.strictEqual(newForm.elements.title.focused, true);
  assert.strictEqual(doc.ok.textContent, 'Added FF-9');
});

test('a title already in the new form is not overwritten by the old form', async () => {
  const { newForm } = await run({ typedDuringRedraw: true, newTitle: 'Typed in the new form' });
  assert.strictEqual(newForm.elements.title.value, 'Typed in the new form');
});
