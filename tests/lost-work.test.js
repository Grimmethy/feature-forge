const test = require('node:test');
const assert = require('node:assert');
const { LOST_WORK, isLostWork, lostWorkTag, stateText, refileButton } = require('../web/lost-work.js');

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

test('lost work gets a Refile button naming the item, the piece and the unbuilt count', () => {
  const b = refileButton(lostHub, 'FF-1', '1c');
  assert.match(b, /data-refile="FF-1"/);
  assert.match(b, /data-refilepiece="1c"/);
  assert.match(b, /the 1 unbuilt piece\(s\)/);
  assert.match(b, />Refile</);
  assert.match(refileButton({ state: LOST_WORK }, 'FF-2', ''), /data-refilepiece=""/);
});

test('anything that is not lost work gets no Refile button', () => {
  for (const s of [undefined, null, {}, { state: 'merged' }, { state: 'review' }]) assert.strictEqual(refileButton(s, 'FF-1', ''), '');
});

test('the Refile button escapes the item id', () => {
  assert.doesNotMatch(refileButton(lostHub, '<x>', ''), /<x>/);
});

// Mutant kill notes (checked by reading web/lost-work.js):
// - lostWide kills a tag that reports total instead of merged (would read "5 of 5").
// - lostWide kills a refile count of total minus merged (would read 4, not 2); lostHub cannot, since 3 - 2 = 1 = unbuilt.length.
// - the isLostWork-true test kills isLostWork returning false for lost hubs.
// - the piece-escape test kills a refile button that writes the piece id unescaped.
const lostWide = { state: LOST_WORK, status: 'coordinating', reason: 'lost work: needs rework; 1 of 5 pieces merged', lost: { merged: 1, total: 5, unbuilt: ['p2', 'p4'] } };

test('a wide lost hub counts its merged pieces, not its total, and asks for its unbuilt pieces only', () => {
  assert.match(lostWorkTag(lostWide), /\(1 of 5 pieces merged\)/);
  assert.match(refileButton(lostWide, 'FF-3', ''), /the 2 unbuilt piece\(s\)/);
});

test('lost work is recognised as lost work', () => {
  assert.strictEqual(isLostWork(lostHub), true);
  assert.strictEqual(isLostWork(lostWide), true);
  assert.strictEqual(isLostWork({ state: LOST_WORK }), true);
});

test('the Refile button escapes the piece id', () => {
  const b = refileButton(lostHub, 'FF-1', '"><x');
  assert.doesNotMatch(b, /<x/);
  assert.match(b, /data-refilepiece="&quot;&gt;&lt;x"/);
});
