// The Grill panel's error line: a turn that worked must not print 'Error: undefined', a real failure still shows its text.
// gErrText is cut out of web/index.html and run; a static check proves gstream uses it for both the error event and the catch.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('function gErrText(v){');
const end = html.indexOf('\nasync function gstream(', start);
assert.ok(start > 0 && end > start, 'gErrText is in index.html');
const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(html.slice(start, end), sandbox);
const t = (v) => sandbox.gErrText(v);

test('nothing to show for undefined, null and an event with no text', () => {
  assert.equal(t(undefined), '');
  assert.equal(t(null), '');
  assert.equal(t({ type: 'error' }), '');
  assert.equal(t({ type: 'error', error: undefined }), '');
});
test('a string, an Error and an object with error or message text keep their text', () => {
  assert.equal(t('boom'), 'boom');
  assert.equal(t(new Error('HTTP 500')), 'HTTP 500');
  assert.equal(t({ type: 'error', error: 'claude failed' }), 'claude failed');
  assert.equal(t({ type: 'error', message: 'stopped' }), 'stopped');
});
test('gstream formats both the error event and the catch through gErrText', () => {
  const g = html.slice(html.indexOf('async function gstream('), html.indexOf('function gKilled('));
  assert.ok(g.includes("gErrText(ev)"));
  assert.ok(g.includes("gErrText(e)"));
  assert.ok(!g.includes("'Error: '+ev.error"));
  assert.ok(!g.includes("'Error: '+e.message"));
});
