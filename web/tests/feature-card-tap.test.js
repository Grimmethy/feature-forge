// A feature card tap: openRow reports a missing entry host and rethrows a failed open to its caller.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');

const WEB = path.join(__dirname, '..');
const { createAdapter, LINE } = require(path.join(WEB, 'work-queue-adapter.js'));

const f = (slug, extra) => Object.assign({ slug, title: slug.toUpperCase(), status: 'Planned', ticked: 0, total: 2, repo: '' }, extra);
const FEATURES = [f('a'), f('b')];

function hostOf(over) {
  const state = { features: FEATURES.slice(), order: [], rankSync: null, sorting: false };
  const calls = [];
  const host = {
    get: () => state,
    set: (patch) => Object.assign(state, patch),
    loaded: () => true,
    filtered: () => state.features,
    api: async () => ({ order: [], rankSync: null }),
    post: async () => ({ order: [], rankSync: null, features: [] }),
    toast: (m) => calls.push(['toast', m]),
    changed: () => calls.push(['changed']),
    openFeature: async (slug) => calls.push(['open', slug]),
    openStall: async (slug) => calls.push(['stall', slug])
  };
  Object.assign(host, over);
  return { host, calls };
}

test('a rejecting openFeature rejects the openRow call with its own error', async () => {
  const { host } = hostOf({ openFeature: async () => { throw new Error('entry boom'); } });
  const a = createAdapter(host);
  await assert.rejects(a.openRow({ id: 'a' }), /entry boom/);
});

test('a host with no openFeature makes openRow throw the named reason', () => {
  const { host } = hostOf({ openFeature: undefined });
  const a = createAdapter(host);
  assert.throws(() => a.openRow({ id: 'a' }), (e) => e.message === 'Feature has no entry host');
});

test('the LINE divider opens nothing and returns nothing', () => {
  const { host, calls } = hostOf();
  const a = createAdapter(host);
  assert.strictEqual(a.openRow({ id: LINE }), undefined);
  assert.deepStrictEqual(calls, []);
});
