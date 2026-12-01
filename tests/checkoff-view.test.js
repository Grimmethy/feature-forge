const test = require('node:test');
const assert = require('node:assert');
const { doneNote, sweepHtml } = require('../web/checkoff-view.js');

test('doneNote: a Mark done tick names its reason and can be undone; an older hand tick cannot; done by another task names the ids; a merge has no note', () => {
  assert.deepStrictEqual(doneNote({ manual: 'true', marked: '2026-12-01T06:00:00Z', superseded: 'built in HUB0014', 'done-by': 'abc1234' }),
    { kind: 'hand', text: 'marked done by hand: built in HUB0014', title: 'done by abc1234, marked 2026-12-01T06:00:00Z', undo: true });
  assert.strictEqual(doneNote({ manual: 'true', marked: 'T' }).text, 'marked done by hand: no reason recorded');
  assert.deepStrictEqual(doneNote({ manual: 'true', merged: 'abc1234' }), { kind: 'hand-old', text: 'ticked by hand', title: '', undo: false });
  assert.deepStrictEqual(doneNote({ merged: 'T', 'done-by': 'adhoc-a-1,adhoc-b-2' }), { kind: 'other', text: 'done by another task', title: 'adhoc-a-1, adhoc-b-2', undo: false });
  assert.strictEqual(doneNote({ merged: 'T', task: 'x' }), null);
  assert.strictEqual(doneNote(null), null);
});

test('sweepHtml: a dry run lists both piles and offers the tick button only when something is clear', () => {
  const dry = sweepHtml({ dryRun: true, features: 3, ticked: [{ slug: 'feat-a', item: 'FF-1', why: 'done by adhoc-x-1 (merged)' }], undecided: [{ slug: 'feat-b', item: 'FF-2/2a', why: 'lost work: needs rework' }] });
  assert.match(dry, /Dry run: nothing was changed/);
  assert.match(dry, /id="bSweepTick"[^>]*>Tick the 1 clear case</);
  assert.match(dry, /id="sweepTicked" data-count="1">Would tick \(1\)/);
  assert.match(dry, /id="sweepUndecided" data-count="1">Not decided, left open \(1\)/);
  assert.match(dry, /feat-a/); assert.match(dry, /lost work: needs rework/);
  const none = sweepHtml({ dryRun: true, features: 3, ticked: [], undecided: [] });
  assert.doesNotMatch(none, /bSweepTick/);
  assert.match(none, /nothing clear to tick/);
});

test('sweepHtml: a real run says what was ticked and has no button; an error is shown; text is escaped', () => {
  const real = sweepHtml({ dryRun: false, features: 2, ticked: [{ slug: 'a', item: 'FF-1', why: 'x' }, { slug: 'b', item: 'FF-2', why: 'y' }], undecided: [] });
  assert.match(real, /Done: 2 items ticked/);
  assert.match(real, />Ticked \(2\)</);
  assert.doesNotMatch(real, /bSweepTick/);
  assert.match(sweepHtml({ error: 'registry <gone>' }), /could not run: registry &lt;gone&gt;/);
  assert.match(sweepHtml({ dryRun: true, ticked: [{ slug: '<b>', item: 'FF-1', why: '"q"' }], undecided: [] }), /&lt;b&gt;.*&quot;q&quot;/s);
});
