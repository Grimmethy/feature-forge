// The checklist jump field: the jump functions are cut out of web/index.html and run in a sandbox, so the real code is what is tested.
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

// Runs jumpTo() against stubbed $, document and msItems. Every stub lives on the sandbox only.
function runJump({ value, count, hasRow }) {
  const out = { textContent: 'unset' };
  const acts = { style: { display: 'none' } };
  const scrolls = [];
  const selectors = [];
  const rowEl = hasRow
    ? { querySelector(sel) { return sel === '.acts' ? acts : null; }, scrollIntoView(o) { scrolls.push(o); } }
    : null;
  sandbox.$ = id => (id === 'item-jump' ? { value } : id === 'item-jump-msg' ? out : null);
  sandbox.document = {
    addEventListener() {},
    querySelector(sel) { selectors.push(sel); return rowEl; },
  };
  sandbox.msItems = new Array(count).fill({});
  sandbox.jumpTo();
  return { out, acts, scrolls, selectors };
}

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

test('the lower bound 1 is valid', () => {
  assert.equal(sandbox.jumpMessage('1', 35), null);
});

test('the upper bound equal to the count is valid', () => {
  assert.equal(sandbox.jumpMessage('35', 35), null);
  assert.equal(sandbox.jumpMessage('34', 34), null);
});

test('count plus one is out of range', () => {
  assert.equal(sandbox.jumpMessage('36', 35), 'Enter a number from 1 to 35.');
});

test('0 and -1 are out of range', () => {
  assert.equal(sandbox.jumpMessage('0', 35), 'Enter a number from 1 to 35.');
  assert.equal(sandbox.jumpMessage('-1', 35), 'Enter a number from 1 to 35.');
});

test('non-integer input is rejected', () => {
  assert.equal(sandbox.jumpMessage('1.5', 35), 'Enter a number from 1 to 35.');
  assert.equal(sandbox.jumpMessage('abc', 35), 'Enter a number from 1 to 35.');
});

test('blank input, including only spaces, is rejected', () => {
  assert.equal(sandbox.jumpMessage('   ', 35), 'Enter a number from 1 to 35.');
});

test('a null value is rejected with the out-of-range message', () => {
  assert.equal(sandbox.jumpMessage(null, 34), 'Enter a number from 1 to 34.');
});

test('the jump field is a number input with max set to the item count', () => {
  const field = sandbox.jumpHtml(34);
  assert.match(field, /id="item-jump"/);
  assert.match(field, /type="number"/);
  assert.match(field, /max="34"/);
});

test('the jump field min is 1 and max follows the count argument', () => {
  const field = sandbox.jumpHtml(12);
  assert.match(field, /min="1"/);
  assert.match(field, /max="12"/);
  assert.doesNotMatch(field, /max="34"/);
});

test('the jump field calls jumpTo on change and on Enter', () => {
  const field = sandbox.jumpHtml(34);
  assert.match(field, /onchange="jumpTo\(\)"/);
  assert.match(field, /onkeydown="if\(event\.keyCode===13\)\{event\.preventDefault\(\);jumpTo\(\)\}"/);
});

test('the status element is a live status region', () => {
  assert.match(sandbox.jumpHtml(34), /<small id="item-jump-msg" role="status"><\/small>/);
});

test('jumpTo with an out-of-range value shows the message and does not scroll', () => {
  const r = runJump({ value: '0', count: 34, hasRow: true });
  assert.equal(r.out.textContent, 'Enter a number from 1 to 34.');
  assert.equal(r.selectors.length, 0);
  assert.equal(r.scrolls.length, 0);
  assert.equal(r.acts.style.display, 'none');
});

test('jumpTo with a non-integer value shows the message and does not scroll', () => {
  const r = runJump({ value: 'abc', count: 34, hasRow: true });
  assert.equal(r.out.textContent, 'Enter a number from 1 to 34.');
  assert.equal(r.scrolls.length, 0);
});

test('jumpTo with a missing row shows the not-in-list message and does not scroll', () => {
  const r = runJump({ value: '40', count: 50, hasRow: false });
  assert.equal(r.out.textContent, 'Item 40 is not in this list.');
  assert.deepEqual(r.selectors, ['#ckrows .row[data-item-number="40"]']);
  assert.equal(r.scrolls.length, 0);
});

test('jumpTo with an existing row unhides its actions and scrolls to it once', () => {
  const r = runJump({ value: '5', count: 10, hasRow: true });
  assert.equal(r.out.textContent, '');
  assert.equal(r.acts.style.display, '');
  assert.equal(r.scrolls.length, 1);
  assert.deepEqual(r.scrolls[0], { block: 'center' });
});
