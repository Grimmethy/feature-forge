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
  assert.strictEqual(v.lineHtml(green), '');
  assert.match(v.lineHtml(red), /data-stall="a"/);
  assert.strictEqual(v.stalledCount([red, yellow, green, done]), 2);
});

test('the note escapes the question text', () => {
  const html = v.noteHtml(red);
  assert.match(html, /Which &lt;b&gt;format&lt;\/b&gt;\?/);
  assert.strictEqual(v.noteHtml(green), '');
});
