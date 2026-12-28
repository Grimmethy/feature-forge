// The pinned copy of the work-queue module: complete, versioned, readable through index.js, and throwing when a part is missing.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const DIR = path.join(__dirname, '..', 'vendor', 'work-queue');
const read = (name) => fs.readFileSync(path.join(DIR, name), 'utf8');
const SCRIPTS = ['row-model.js', 'list-renderer.js', 'list-paging.js', 'list-view.js'];

test('the copy is complete and names a released version', () => {
  assert.match(read('VERSION'), /^\d+\.\d+\.\d+\n$/);
  for (const name of [...SCRIPTS, 'list-view.css', 'LICENSE', 'index.js']) assert.ok(read(name).length > 0, name);
});

test('the copy script is documented beside the copy', () => {
  const readme = fs.readFileSync(path.join(DIR, '..', 'README.md'), 'utf8');
  assert.match(readme, /node scripts\/vendor\.js <feature-forge checkout>\/web\/vendor\/work-queue/);
});

test('index.js in node answers the four parts', () => {
  const wq = require(path.join(DIR, 'index.js'));
  assert.strictEqual(typeof wq.view.createListView, 'function');
  assert.strictEqual(typeof wq.paging.mergeFeatureOrder, 'function');
  assert.strictEqual(typeof wq.rows.buildRows, 'function');
  assert.strictEqual(typeof wq.renderer.rowHtml, 'function');
});

// The page's way: classic scripts in one global scope, no `module`, no `require`.
function browser(names) {
  const ctx = vm.createContext({});
  for (const name of names) vm.runInContext(read(name), ctx, { filename: name });
  return ctx;
}

test('in a page, index.js sets WorkQueue when every script loaded', () => {
  const ctx = browser([...SCRIPTS, 'index.js']);
  assert.strictEqual(typeof ctx.WorkQueue.view.createListView, 'function');
});

test('in a page, index.js throws, names the missing script and sets nothing', () => {
  for (const lost of ['list-view.js', 'list-paging.js']) {
    const ctx = browser(SCRIPTS.filter((n) => n !== lost && !(lost === 'list-paging.js' && n === 'list-view.js')));
    assert.throws(() => vm.runInContext(read('index.js'), ctx), new RegExp('work-queue module not loaded: .*' + lost.replace('.', '\\.')));
    assert.strictEqual(ctx.WorkQueue, undefined);
  }
});

// One per part: with that part's script absent, index.js must throw and name the script.
const PART_SCRIPT = { rows: 'row-model.js', renderer: 'list-renderer.js', paging: 'list-paging.js', view: 'list-view.js' };
const PART_GLOBAL = { rows: 'WorkQueueRows', renderer: 'WorkQueueRenderer', paging: 'WorkQueueListPaging', view: 'ListView' };
for (const [key, script] of Object.entries(PART_SCRIPT)) {
  const id = { rows: 'I1', renderer: 'I2', paging: 'I3', view: 'I4' }[key];
  test(`kills ${id}: ${key} part missing throws`, () => {
    const ctx = browser(SCRIPTS);
    ctx[PART_GLOBAL[key]] = undefined;
    assert.throws(() => vm.runInContext(read('index.js'), ctx), new RegExp('work-queue module not loaded: ' + script.replace('.', '\\.')));
    assert.strictEqual(ctx.WorkQueue, undefined);
  });
}
