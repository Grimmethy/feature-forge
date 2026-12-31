// The Grill panel's live reply drops the local model's working markers (CONTEXT-LOG:, TASK-REF:, END-TEMPLATE), as the saved interview already does.
// gStripMarkers is cut out of web/index.html and run; a static check proves gstream builds the bubble from it.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('function gStripMarkers(t){');
const end = html.indexOf('\nasync function gstream(', start);
assert.ok(start > 0 && end > start, 'gStripMarkers is in index.html');
const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(html.slice(start, end), sandbox);
const strip = (v) => sandbox.gStripMarkers(v);

test('markers glued to the last sentence are cut, with everything after the first marker', () => {
  assert.equal(strip('Which repo owns it? ...checklist-diff.CONTEXT-LOG: Feature grill for x\nTASK-REF: abc\nEND-TEMPLATE'), 'Which repo owns it? ...checklist-diff.');
  assert.equal(strip('One question?\n\nTASK-REF: adhoc-1\nEND-TEMPLATE'), 'One question?');
});
test('a trailing END-TEMPLATE alone is cut', () => {
  assert.equal(strip('Done.\nEND-TEMPLATE'), 'Done.');
});
test('a reply without markers is unchanged, and nothing in gives an empty string', () => {
  assert.equal(strip('A plain question about context-log files?'), 'A plain question about context-log files?');
  assert.equal(strip(''), '');
  assert.equal(strip(undefined), '');
});
test('gstream shows the stripped text of everything received so far', () => {
  assert.match(html, /raw\+=ev\.text;bub\.textContent=gStripMarkers\(raw\)/);
});
