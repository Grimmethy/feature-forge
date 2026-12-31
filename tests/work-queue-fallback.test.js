const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.join(__dirname, '..', 'web');
const loaderSrc = fs.readFileSync(path.join(root, 'vendor/work-queue/index.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');

function load(globals) {
  const ctx = Object.assign({}, globals);
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(loaderSrc, ctx);
  return ctx;
}

test('loader throws when parts are missing and leaves WorkQueue unset', () => {
  const ctx = { globalThis: null };
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  assert.throws(() => vm.runInContext(loaderSrc, ctx), /work-queue module not loaded/);
  assert.strictEqual(ctx.WorkQueue, undefined);
});

test('loader sets WorkQueue when all four parts exist', () => {
  const ctx = load({ WorkQueueRows: {}, WorkQueueRenderer: {}, WorkQueueListPaging: {}, ListView: {} });
  assert.ok(ctx.WorkQueue);
});

test('the note sits in the sidebar header with the specified text', () => {
  const header = html.match(/<div id="side">\s*<header>[\s\S]*?<\/header>/)[0];
  assert.ok(header.includes('id="wqNote"'));
  assert.ok(header.includes('Work queue module not loaded — using legacy list.'));
});

test('the page null-checks window.WorkQueue, logs, and shows the note', () => {
  assert.match(html, /KEEP until work-queue module is stable/);
  assert.match(html, /const workQueue=window\.WorkQueue\|\|null;/);
  assert.match(html, /if\(!workQueue\)\{console\.error\([^\n]*\$\('wqNote'\)\.hidden=false\}/);
});
