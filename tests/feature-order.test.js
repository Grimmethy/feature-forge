const test = require('node:test');
const assert = require('node:assert');
const { splitPlaced, orderAfterDrop, syncNote } = require('../web/feature-order.js');

const F = ['apple', 'banana', 'cherry', 'durian'].map(slug => ({ slug }));
const slugs = rows => rows.map(f => f.slug);

test('splitPlaced: placed rows in saved order, the rest in list order; unknown and repeated slugs ignored', () => {
  const s = splitPlaced(F, ['cherry', 'ghost', 'apple', 'cherry']);
  assert.deepStrictEqual([slugs(s.placed), slugs(s.unplaced)], [['cherry', 'apple'], ['banana', 'durian']]);
  assert.deepStrictEqual(slugs(splitPlaced(F, []).unplaced), ['apple', 'banana', 'cherry', 'durian']);
  assert.deepStrictEqual(splitPlaced(null, null), { placed: [], unplaced: [] });
});

test('orderAfterDrop: insert above a placed row, move within the order, append at the end, unrank', () => {
  const order = ['cherry', 'apple'];
  assert.deepStrictEqual(orderAfterDrop(order, 'banana', { before: 'apple' }), ['cherry', 'banana', 'apple']);
  assert.deepStrictEqual(orderAfterDrop(order, 'banana', { before: 'cherry' }), ['banana', 'cherry', 'apple']);
  assert.deepStrictEqual(orderAfterDrop(order, 'apple', { before: 'cherry' }), ['apple', 'cherry']);
  assert.deepStrictEqual(orderAfterDrop(order, 'banana', { end: true }), ['cherry', 'apple', 'banana']);
  assert.deepStrictEqual(orderAfterDrop(order, 'cherry', { end: true }), ['apple', 'cherry']);
  assert.deepStrictEqual(orderAfterDrop(order, 'cherry', { unrank: true }), ['apple']);
  assert.deepStrictEqual(orderAfterDrop([], 'banana', { end: true }), ['banana']);
  assert.deepStrictEqual(order, ['cherry', 'apple'], 'the saved order is not changed in place');
});

test('orderAfterDrop: null when nothing changes or the drop makes no sense', () => {
  const order = ['cherry', 'apple'];
  assert.strictEqual(orderAfterDrop(order, 'apple', { end: true }), null);
  assert.strictEqual(orderAfterDrop(order, 'cherry', { before: 'apple' }), null);
  assert.strictEqual(orderAfterDrop(order, 'banana', { unrank: true }), null);
  assert.strictEqual(orderAfterDrop(order, 'apple', { before: 'apple' }), null);
  assert.strictEqual(orderAfterDrop(order, 'banana', { before: 'durian' }), null, 'the target is not a placed row');
  assert.strictEqual(orderAfterDrop(order, '', { end: true }), null);
  assert.strictEqual(orderAfterDrop(order, 'banana', null), null);
});

test('syncNote: nothing with no order or a good push; a note with the reason otherwise', () => {
  assert.strictEqual(syncNote([], { synced: false, error: 'never pushed' }), '');
  assert.strictEqual(syncNote(['a'], { synced: true, error: null }), '');
  assert.strictEqual(syncNote(['a'], { synced: false, error: 'connection refused' }), 'Rank not synced: connection refused');
  assert.strictEqual(syncNote(['a'], null), 'Rank not synced');
});

test('rankMap: Done features get no number and the others are numbered from 1 down the saved order', () => {
  const { rankMap } = require('../web/feature-order.js');
  const rows = [{ slug: 'a', status: 'Done' }, { slug: 'b', status: 'Building' }, { slug: 'c', status: 'Done' }, { slug: 'd', status: 'Planned' }, { slug: 'e', status: 'Planned' }];
  assert.deepStrictEqual(rankMap(rows, ['a', 'b', 'c', 'd']), { b: 1, d: 2 });
  assert.deepStrictEqual(rankMap(rows, ['d', 'ghost', 'a', 'b']), { d: 1, b: 2 });
  assert.deepStrictEqual(rankMap(rows, []), {});
  assert.deepStrictEqual(rankMap(null, null), {});
});
