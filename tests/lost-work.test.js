const test = require('node:test');
const assert = require('node:assert');
const { LOST_WORK, isLostWork, lostWorkTag, stateText } = require('../web/lost-work.js');

const lostHub = { state: LOST_WORK, status: 'coordinating', reason: 'lost work: needs rework; 2 of 3 pieces merged, unbuilt: p3; reason: "stuck" <b>', lost: { merged: 2, total: 3, unbuilt: ['p3'] } };

test('the label is the one the server sends', () => {
  assert.strictEqual(LOST_WORK, 'lost work: needs rework');
});

test('a lost hub gets a tag with the piece count and the full reason as its title, escaped', () => {
  const html = lostWorkTag(lostHub);
  assert.strictEqual(html, '<span class="tag lost" title="lost work: needs rework; 2 of 3 pieces merged, unbuilt: p3; reason: &quot;stuck&quot; &lt;b&gt;">lost work: needs rework (2 of 3 pieces merged)</span>');
});

test('a lost single task has no piece count, and a missing reason falls back to the label', () => {
  assert.strictEqual(lostWorkTag({ state: LOST_WORK, lost: { merged: 0, total: 0 } }), '<span class="tag lost" title="lost work: needs rework">lost work: needs rework</span>');
  assert.strictEqual(lostWorkTag({ state: LOST_WORK }), '<span class="tag lost" title="lost work: needs rework">lost work: needs rework</span>');
});

test('every other state, and no state, gives no tag', () => {
  for (const s of [undefined, null, {}, { state: 'merged' }, { state: 'review', lost: { total: 3 } }, { state: 'Lost work: needs rework' }]) {
    assert.strictEqual(lostWorkTag(s), '');
    assert.strictEqual(isLostWork(s), false);
  }
});

test('the task line shows the state text for ordinary states and leaves it to the tag for lost work', () => {
  assert.strictEqual(stateText({ state: 'awaiting merge' }), ' · awaiting merge');
  assert.strictEqual(stateText({ state: '<i>x' }), ' · &lt;i&gt;x');
  assert.strictEqual(stateText(lostHub), '');
  assert.strictEqual(stateText(undefined), '');
  assert.strictEqual(stateText({}), '');
});
