// A refusal 'file FF-x first: ...' offers one button that files the dependency first (friction 2427). The helper source is cut out of web/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('function offerChain(');
const end = html.indexOf('function displayError(');
assert.ok(start > 0 && end > start, 'offerChain is in index.html');

function run(text, id) {
  const kids = [];
  const msg = { textContent: text, appendChild: (n) => kids.push(n) };
  const sandbox = { document: { createElement: () => ({ dataset: {}, textContent: '' }), createTextNode: (t) => ({ text: t }) } };
  vm.createContext(sandbox);
  vm.runInContext(html.slice(start, end) + '; offerChain(msg, id);', Object.assign(sandbox, { msg, id }));
  return kids.filter((k) => k.dataset);
}

test('a file-first refusal gets a button that files the item with its dependencies', () => {
  const [b] = run('file FF-3 first: FF-4 waits for it', 'FF-4');
  assert.strictEqual(b.textContent, 'File FF-3 first, then FF-4');
  assert.strictEqual(b.dataset.file, 'FF-4');
  assert.strictEqual(b.dataset.chain, '1');
});

test('a piece refusal names the piece, and other messages get no button', () => {
  assert.strictEqual(run('file 2a first: 2b comes after it', 'FF-2')[0].textContent, 'File 2a first, then FF-2');
  assert.strictEqual(run('polling language in this item', 'FF-2').length, 0);
});

test('the File handler sends withDeps only for the chain button', () => {
  assert.match(html, /withDeps:fb\.dataset\.chain==='1'/);
});

test('the File handler offers the button after a refusal', () => {
  assert.match(html, /offerChain\(msg,id\);return/);
});
