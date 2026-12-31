// Create repo: after Create now succeeds the panel heading no longer says the repo does not exist yet.
// rcDone is cut out of web/index.html and run with fakes; a second check proves the Create now handler calls it after the post.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('function rcDone(name){');
const end = html.indexOf('\n', start);
assert.ok(start > 0 && end > start, 'rcDone is in index.html');

test('rcDone replaces the "does not exist yet" heading and hides the Create repo button', () => {
  const h3 = { textContent: 'foo does not exist yet' };
  const plan = { style: { display: '' } };
  const box = { querySelector: (sel) => (sel === 'h3' ? h3 : null) };
  const sandbox = { $: (id) => (id === 'rcreate' ? box : id === 'rcplan' ? plan : null) };
  vm.createContext(sandbox);
  vm.runInContext(html.slice(start, end), sandbox);
  sandbox.rcDone('foo');
  assert.equal(h3.textContent, 'foo is created');
  assert.equal(plan.style.display, 'none');
});

test('rcDone does nothing when the panel is gone', () => {
  const sandbox = { $: () => null };
  vm.createContext(sandbox);
  vm.runInContext(html.slice(start, end), sandbox);
  sandbox.rcDone('foo');
});

test('the Create now handler calls rcDone after the create request and before the repo refresh', () => {
  const i = html.indexOf("post('/api/repos/create'");
  const j = html.indexOf('rcDone(name)', i);
  const k = html.indexOf('await refreshRepo()', i);
  assert.ok(i > 0 && j > i && k > j);
});
