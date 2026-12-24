const test = require('node:test');
const assert = require('node:assert');
const v = require('../web/stall-view.js');

const red = { slug: 'a', stall: { colour: 'red', line: 'FF-4 waits on a question · 20h', more: 2, detail: 'Which <b>format</b>?' } };
const yellow = { slug: 'b', stall: { colour: 'yellow', line: 'FF-1 waiting for a lane · 2h', more: 0, detail: '' } };
const green = { slug: 'c', stall: { colour: 'green', line: '', more: 0, detail: '' } };
const done = { slug: 'd', stall: null };

test('bar class follows the stall colour; done features keep the plain bar', () => {
  assert.deepStrictEqual([red, yellow, green, done].map(v.barClass), ['bar red', 'bar yellow', 'bar green', 'bar']);
});

test('only red and yellow count as stalled and get a line, with +N more', () => {
  assert.deepStrictEqual([red, yellow, green, done].map(v.isStalled), [true, true, false, false]);
  assert.strictEqual(v.lineText(red), 'FF-4 waits on a question · 20h +2 more');
  assert.strictEqual(v.lineText(yellow), 'FF-1 waiting for a lane · 2h');
  assert.doesNotMatch(v.lineHtml(green), /data-stall/);   // FF-2: a green card now says what merged last (here: nothing yet)
  assert.match(v.lineHtml(red), /data-stall="a"/);
  assert.strictEqual(v.stalledCount([red, yellow, green, done]), 2);
});

test('the note escapes the question text', () => {
  const html = v.noteHtml(red);
  assert.match(html, /Which &lt;b&gt;format&lt;\/b&gt;\?/);
  assert.strictEqual(v.noteHtml(green), '');
});

// FF-2 (owner 2026-12-06): green cards show the last merge.
const greenMerged = { slug: 'e', stall: { colour: 'green', line: '', more: 0, detail: '', lastMerge: { label: 'FF-3', title: 'Stall colours', at: 1000 } } };
test('a green card shows the last merge with its age; none merged says so', () => {
  assert.strictEqual(v.mergeText(greenMerged, 1000 + 2 * 3600), 'Last merged: FF-3 Stall colours · 2h');
  assert.strictEqual(v.mergeText(greenMerged, 1000 + 125), 'Last merged: FF-3 Stall colours · 2m');
  assert.strictEqual(v.mergeText(green), 'Nothing merged yet');
  assert.match(v.lineHtml(greenMerged, 1000 + 3 * 86400), /Last merged: FF-3 Stall colours · 3d/);
  assert.doesNotMatch(v.lineHtml(greenMerged, 2000), /data-stall/);
});
test('red and yellow keep their stall line only; done shows nothing', () => {
  const redM = { slug: 'r', stall: Object.assign({}, red.stall, { lastMerge: { label: 'FF-1', title: 'x', at: 1 } }) };
  assert.strictEqual(v.mergeText(redM, 5000), '');
  assert.strictEqual(v.lineText(redM), 'FF-4 waits on a question · 20h +2 more');
  assert.doesNotMatch(v.lineHtml(redM, 5000), /Last merged/);
  assert.strictEqual(v.lineHtml(done), '');
});

test('the age of the last merge stays outside the cut title part', () => {
  const long = { slug: 'l', stall: { colour: 'green', line: '', more: 0, detail: '', lastMerge: { label: 'FF-1', title: 'A very long title that will be cut on a narrow card', at: 0 } } };
  const html = v.lineHtml(long, 3 * 86400);
  assert.match(html, /<span class="t">Last merged: FF-1 A very long title that will be cut on a narrow card<\/span><span class="a"> · 3d<\/span>/);
  assert.match(v.lineHtml(green), /<span class="t">Nothing merged yet<\/span>/);
});

// FF-3 (owner 2026-12-07): 'Blocked' = red only, 'Waiting' = yellow only; no 'Stalled' filter; the list keeps rank order.
test('Blocked lists only red features and Waiting only yellow, with their counts', () => {
  const all = [red, yellow, green, done];
  assert.deepStrictEqual(all.map(f => v.matches('Blocked', f)), [true, false, false, false]);
  assert.deepStrictEqual(all.map(f => v.matches('Waiting', f)), [false, true, false, false]);
  assert.deepStrictEqual(v.counts(all), { Blocked: 1, Waiting: 1 });
  assert.deepStrictEqual(v.filterNames(), ['Blocked', 'Waiting']);
  assert.strictEqual(v.matches('Stalled', red), false);
  const red2 = { slug: 'r9', stall: { colour: 'red', line: 'z', more: 0 } };
  assert.deepStrictEqual(v.counts([red, red2, yellow, green, done]), { Blocked: 2, Waiting: 1 });
  assert.strictEqual(v.blockedCount([red, red2, yellow]), 2);
  assert.strictEqual(v.waitingCount([red, red2, yellow]), 1);
});
test('filtering keeps the order it is given (Feature Forge rank order)', () => {
  const r2 = { slug: 'r2', stall: { colour: 'red', line: 'x', more: 0 } };
  const y2 = { slug: 'y2', stall: { colour: 'yellow', line: 'y', more: 0 } };
  const ranked = [r2, yellow, green, red, y2, done];
  assert.deepStrictEqual(ranked.filter(f => v.matches('Blocked', f)).map(f => f.slug), ['r2', 'a']);
  assert.deepStrictEqual(ranked.filter(f => v.matches('Waiting', f)).map(f => f.slug), ['b', 'y2']);
});
test('the board page wires the two filters and has no Stalled filter', () => {
  const html = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'web', 'index.html'), 'utf8');
  assert.match(html, /stallView\.filterNames\(\)/);
  assert.match(html, /stallView\.matches\(filter,f\)/);
  assert.doesNotMatch(html, /'Stalled'/);
});
