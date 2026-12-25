// Direct assertions on the vendored list-paging.js helpers: one test per mutant that the branch must kill.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');

const paging = require(path.join(__dirname, '..', 'vendor', 'work-queue', 'list-paging.js'));

test('kills M1: nextPageRequest stops exactly at the last row', () => {
  assert.deepStrictEqual(paging.nextPageRequest({ offset: 0, limit: 50 }, 50), { offset: 0, limit: 0 });
  assert.deepStrictEqual(paging.nextPageRequest({ offset: 0, limit: 50 }, 51), { offset: 50, limit: 50 });
});

test('kills M2: nextPageRequest default limit is 50', () => {
  assert.deepStrictEqual(paging.nextPageRequest(undefined, 60), { offset: 50, limit: 50 });
  assert.deepStrictEqual(paging.nextPageRequest({}, 60), { offset: 50, limit: 50 });
});

test('kills M3: nextPageRequest advances past the current page', () => {
  assert.deepStrictEqual(paging.nextPageRequest({ offset: 10, limit: 20 }, 100), { offset: 30, limit: 20 });
});

test('kills M4: filterCountsFromIndex counts each row once', () => {
  const out = paging.filterCountsFromIndex([{ kind: 'a', severity: 'red' }]);
  assert.deepStrictEqual(out.byKind, { a: 1 });
  assert.deepStrictEqual(out.bySeverity, { red: 1 });
});

test('kills M5: countsOf reports yellow from the yellow bucket', () => {
  assert.deepStrictEqual(
    paging.countsOf([{ severity: 'yellow' }, { severity: 'yellow' }, { severity: 'muted' }]),
    { all: 3, red: 0, orange: 0, yellow: 2, muted: 1 }
  );
});

test('kills M6: filterCountsFromIndex ignores a truthy non-array input', () => {
  assert.deepStrictEqual(paging.filterCountsFromIndex('ab'), { byKind: {}, bySeverity: {} });
  assert.deepStrictEqual(paging.filterCountsFromIndex(null), { byKind: {}, bySeverity: {} });
});

test('kills M7: mergeFeatureOrder drops duplicate ids in the moved list', () => {
  assert.deepStrictEqual(
    paging.mergeFeatureOrder(['a', 'b', 'c'], ['c', 'c', 'a']),
    ['c', 'b', 'a']
  );
});

test('kills M8: mergeFeatureOrder does not add ids the ranking lacks', () => {
  assert.deepStrictEqual(
    paging.mergeFeatureOrder(['a', 'b', 'c'], ['z', 'c']),
    ['a', 'b', 'c']
  );
});
