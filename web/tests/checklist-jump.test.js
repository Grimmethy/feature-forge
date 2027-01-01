// The checklist jump field: jumpMessage is cut out of web/index.html and run in a sandbox, so the real code is what is tested.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('// Jump to item:');
const end = html.indexOf('function checklistHtml(items){');
assert.ok(start > 0 && end > start, 'the jump functions are in index.html');
const source = html.slice(start, end);

const sandbox = { document: { addEventListener() {} }, $: () => null, msItems: [] };
vm.createContext(sandbox);
vm.runInContext(source, sandbox);

test('input 0 gives the out-of-range message', () => {
  assert.equal(sandbox.jumpMessage('0', 34), 'Enter a number from 1 to 34.');
});

test('input 35 with 34 items gives the out-of-range message', () => {
  assert.equal(sandbox.jumpMessage('35', 34), 'Enter a number from 1 to 34.');
});

test('an empty value gives the out-of-range message', () => {
  assert.equal(sandbox.jumpMessage('', 34), 'Enter a number from 1 to 34.');
});

test('a valid number gives no message', () => {
  assert.equal(sandbox.jumpMessage('7', 34), null);
});

test('the jump field is a number input with max set to the item count', () => {
  const field = sandbox.jumpHtml(34);
  assert.match(field, /id="item-jump"/);
  assert.match(field, /type="number"/);
  assert.match(field, /max="34"/);
});
