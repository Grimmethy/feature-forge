const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const mf = require('../milestone-filter.js');

const ms = (n, state) => ({ n, state, source: 'meta' });
const items = [
  { id: 'FF-1', milestone: ms(1, 'in'), held: false },
  { id: 'FF-2', milestone: ms(2, 'later'), held: true },
  { id: 'FF-3', milestone: ms(2, 'in'), held: false },
  { id: 'FF-4', milestone: null, held: false },
  { id: 'FF-5', milestone: ms(12, 'out'), held: true },
];

test('options: All, one button per milestone number in numeric order (no cap), Held, No milestone, each with its count', () => {
  assert.deepStrictEqual(mf.options(items).map(o => [o.key, o.label, o.count]),
    [['all', 'All', 5], ['1', 'Milestone 1', 1], ['2', 'Milestone 2', 2], ['12', 'Milestone 12', 1], ['held', 'Held', 2], ['none', 'No milestone', 1]]);
  assert.deepStrictEqual(mf.options([{ milestone: ms(4096, 'in') }]).map(o => o.key), ['all', '4096']);
});

test('options: no bar at all when no item carries a milestone, and no Held or No milestone button when nothing is held or missing one', () => {
  assert.deepStrictEqual(mf.options([{ id: 'FF-1', milestone: null }]), []);
  assert.deepStrictEqual(mf.options([]), []);
  assert.deepStrictEqual(mf.options([{ milestone: ms(1, 'in') }]).map(o => o.key), ['all', '1']);
});

test('filter: a milestone key keeps that number in any state, held keeps held items, none keeps items without one, all keeps everything', () => {
  const ids = key => mf.filter(items, key).map(i => i.id);
  assert.deepStrictEqual(ids('2'), ['FF-2', 'FF-3']);
  assert.deepStrictEqual(ids('12'), ['FF-5']);
  assert.deepStrictEqual(ids('held'), ['FF-2', 'FF-5']);
  assert.deepStrictEqual(ids('none'), ['FF-4']);
  assert.deepStrictEqual(ids('all'), ['FF-1', 'FF-2', 'FF-3', 'FF-4', 'FF-5']);
  assert.deepStrictEqual(ids(undefined), ['FF-1', 'FF-2', 'FF-3', 'FF-4', 'FF-5']);
});

test('barHtml: plain buttons (no hover), the active one aria-pressed, text escaped, empty for no milestones', () => {
  const html = mf.barHtml(items, '2', s => String(s).replace(/</g, '&lt;'));
  assert.match(html, /<button type="button" data-msfilter="2" aria-pressed="true">Milestone 2 \(2\)<\/button>/);
  assert.match(html, /data-msfilter="all" aria-pressed="false">All \(5\)</);
  assert.doesNotMatch(html, /title=|onmouseover|:hover/);
  assert.strictEqual(mf.barHtml([{ milestone: null }], 'all'), '');
});

test('the page loads the filter, draws the bar above the rows, wraps it and reacts to a tap', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
  assert.match(html, /<script src="milestone-filter.js"><\/script>/);
  assert.match(html, /<div id="msbox">\$\{p\.bar\}<\/div><div id="ckrows">\$\{p\.rows\}<\/div>/);
  assert.match(html, /<span class="tag" data-ms="\$\{esc\(i\.milestone\.n\)\}">Milestone/);
  assert.match(html, /\.msbar\{display:flex;flex-wrap:wrap/);
  assert.match(html, /const mf=ev\.target\.closest\('\[data-msfilter\]'\);if\(mf\)\{msKey=mf\.dataset\.msfilter;msDraw\(\);return\}/);
});
