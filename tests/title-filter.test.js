const test = require('node:test');
const assert = require('node:assert');
const v = require('../web/title-filter.js');

const fs = [
  { slug: 'pipeline-claims', title: 'Pipeline claims tasks by feature rank', repo: 'agent-manager' },
  { slug: 'grill-panel', title: 'Grill panel reopen', repo: 'feature-forge' },
  { slug: 'x', title: 'Other', repo: '' },
];

test('a title fragment matches case-insensitively', () => {
  assert.deepStrictEqual(v.filter(fs, 'CLAIMS TASKS').map(f => f.slug), ['pipeline-claims']);
});
test('a capitalised title word matches a lower-case query', () => {
  assert.deepStrictEqual(v.filter(fs, 'grill panel').map(f => f.slug), ['grill-panel']);
});
test('the slug and the repo match too', () => {
  assert.deepStrictEqual(v.filter(fs, 'grill-panel').map(f => f.slug), ['grill-panel']);
  assert.deepStrictEqual(v.filter(fs, 'forge').map(f => f.slug), ['grill-panel']);
});
test('an empty or blank box shows every feature', () => {
  assert.strictEqual(v.filter(fs, '').length, 3);
  assert.strictEqual(v.filter(fs, '   ').length, 3);
  assert.strictEqual(v.filter(fs, undefined).length, 3);
});
test('a feature with missing fields never throws and does not match', () => {
  assert.deepStrictEqual(v.filter([{ slug: 'a' }, null], 'zzz'), []);
});
