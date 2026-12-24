// The Feature Forge host adapter of the work-queue list: the five functions, what they ask the server, and what a drag saves.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');

const WEB = path.join(__dirname, '..');
const { createAdapter, nextOrder, LINE } = require(path.join(WEB, 'work-queue-adapter.js'));
const view = require(path.join(WEB, 'vendor', 'work-queue', 'list-view.js'));

const f = (slug, extra) => Object.assign({ slug, title: slug.toUpperCase(), status: 'Planned', ticked: 0, total: 2, repo: '' }, extra);
const FEATURES = [f('a'), f('b', { status: 'Filed', stall: { colour: 'red', line: 'FF-1 blocked', more: 0 } }), f('c', { status: 'Done', completed: 100 }),
  f('d', { status: 'Done', completed: 200 }), f('e')];

function hostOf(over) {
  const state = { features: null, order: [], rankSync: null, sorting: false };
  const calls = [];
  let loaded = false;
  const host = {
    get: () => state,
    set: (patch) => { Object.assign(state, patch); if (patch.features) loaded = true; },
    loaded: () => loaded,
    filtered: () => state.features,
    api: async (url) => { calls.push(['GET', url]); return url === '/api/features' ? FEATURES.slice() : { order: ['c', 'b', 'a'], rankSync: { synced: true } }; },
    post: async (url, body) => { calls.push(['POST', url, body]); return { order: body.order, rankSync: { synced: true }, features: FEATURES.slice() }; },
    toast: (m) => calls.push(['toast', m]),
    changed: () => calls.push(['changed']),
    openFeature: async (slug) => calls.push(['open', slug]),
    openStall: async (slug) => calls.push(['stall', slug])
  };
  Object.assign(host, over);
  return { host, state, calls };
}
const posts = (calls) => calls.filter((c) => c[0] === 'POST');

test('the adapter is exactly the five functions the list requires', () => {
  const a = createAdapter(hostOf().host);
  assert.deepStrictEqual(Object.keys(a).sort(), view.ADAPTER_CALLS.slice().sort());
  for (const name of view.ADAPTER_CALLS) assert.strictEqual(typeof a[name], 'function');
});

test('fetchPage reads /api/features and /api/features/order once, then uses what the page holds', async () => {
  const { host, calls } = hostOf();
  const a = createAdapter(host);
  const page = await a.fetchPage(null, 0, 50);
  assert.deepStrictEqual(calls.map((c) => c[1]), ['/api/features', '/api/features/order']);
  assert.deepStrictEqual(page.rows.map((r) => r.id), ['a', 'b', 'c', 'd', 'e']);
  assert.strictEqual(page.features.length, 5);
  assert.deepStrictEqual(page.rankSync, { synced: true });
  await a.fetchPage(null, 0, 50);
  await a.fetchCounts();
  assert.strictEqual(calls.length, 2);
});

test('rows carry the rank of a placed, not-Done feature, the title and the status; a page is a slice', async () => {
  const a = createAdapter(hostOf().host);
  const page = await a.fetchPage(null, 1, 2);
  assert.deepStrictEqual(page.rows.map((r) => [r.id, r.number, r.name, r.chip, r.kind]),
    [['b', '#1', 'B', 'Filed', 'feature'], ['c', '', 'C', 'Done', 'feature']]);
  assert.strictEqual(page.counts.all, 5);
});

test('a view of Done features reads newest completion first; fetchCounts answers the pill counts', async () => {
  const { host, state } = hostOf();
  host.filtered = () => state.features.filter((x) => x.status === 'Done');
  const a = createAdapter(host);
  assert.deepStrictEqual((await a.fetchPage(null, 0, 50)).rows.map((r) => r.id), ['d', 'c']);
  const counts = await a.fetchCounts();
  assert.strictEqual(counts.all, 2);
  assert.deepStrictEqual(counts.pills, { Grilling: 0, Planned: 2, Filed: 1, Building: 0, Done: 2, Other: 0, All: 5, Blocked: 1, Waiting: 0 });
  assert.strictEqual((await a.fetchCounts([f('z')])).pills.All, 1);
});

test('Sort mode shows every feature: ranked, the line, then the rest, whatever the pill says', async () => {
  const { host, state } = hostOf();
  host.filtered = () => [];
  state.sorting = true;
  const rows = (await createAdapter(host).fetchPage(null, 0, 50)).rows;
  assert.deepStrictEqual(rows.map((r) => r.id), ['c', 'b', 'a', LINE, 'd', 'e']);
  assert.deepStrictEqual(rows.map((r) => r.number), ['', '#1', '#2', '', '', '']);
  assert.match(rows[3].name, /^Drag a feature above this line/);
});

test('nextOrder: above the line is ranked, below it is not', () => {
  assert.deepStrictEqual(nextOrder(['c', 'b', 'a'], ['a', 'c', 'b', LINE, 'd', 'e']), ['a', 'c', 'b']);
  assert.deepStrictEqual(nextOrder(['c', 'b', 'a'], ['c', 'b', 'e', LINE, 'a', 'd']), ['c', 'b', 'e']);
  assert.deepStrictEqual(nextOrder([], [LINE, 'a']), []);
});

test('nextOrder: a ranked feature that was not on screen keeps its place', () => {
  assert.deepStrictEqual(nextOrder(['x', 'a', 'y', 'b'], ['b', 'a', LINE]), ['x', 'b', 'y', 'a']);
  assert.deepStrictEqual(nextOrder(['x', 'a', 'y', 'b'], ['b', 'a']), ['x', 'b', 'y', 'a']);
});

test('reorderFeatures posts the whole new ranking to /api/features/order and keeps the answer', async () => {
  const { host, state, calls } = hostOf();
  const a = createAdapter(host);
  state.sorting = true;
  await a.fetchPage(null, 0, 50);
  await a.reorderFeatures(['b', 'c', 'a', LINE, 'd', 'e']);
  assert.deepStrictEqual(posts(calls), [['POST', '/api/features/order', { order: ['b', 'c', 'a'] }]]);
  assert.deepStrictEqual(state.order, ['b', 'c', 'a']);
  assert.ok(calls.some((c) => c[0] === 'changed'));
});

test('reorderFeatures sends nothing when the ranking does not change', async () => {
  const { host, calls } = hostOf();
  const a = createAdapter(host);
  await a.fetchPage(null, 0, 50);
  await a.reorderFeatures(['c', 'b', 'a', LINE, 'e', 'd']);
  assert.deepStrictEqual(posts(calls), []);
  assert.ok(calls.some((c) => c[0] === 'changed'));
});

test('a refused save keeps the old ranking, says why and rejects so the list puts the rows back', async () => {
  const { host, state, calls } = hostOf({ post: async () => { throw new Error('no such feature: zz'); } });
  const a = createAdapter(host);
  await a.fetchPage(null, 0, 50);
  await assert.rejects(a.reorderFeatures(['a', 'c', 'b', LINE]), /no such feature/);
  assert.deepStrictEqual(state.order, ['c', 'b', 'a']);
  assert.deepStrictEqual(calls.filter((c) => c[0] === 'toast'), [['toast', 'Order not saved: no such feature: zz']]);
});

test('rowActions offers the stall line of a stalled feature and nothing else; openRow opens the feature', async () => {
  const { host, calls } = hostOf();
  const a = createAdapter(host);
  const rows = (await a.fetchPage(null, 0, 50)).rows;
  assert.deepStrictEqual(a.rowActions(rows[0]), []);
  const [action] = a.rowActions(rows[1]);
  assert.strictEqual(action.label, 'FF-1 blocked');
  await action.run(rows[1]);
  await a.openRow(rows[0]);
  await a.openRow('e');
  await a.openRow({ id: LINE });
  assert.deepStrictEqual(calls.slice(2), [['stall', 'b'], ['open', 'a'], ['open', 'e']]);
});

test('in a page the adapter file loads quietly when the module did not', () => {
  const vm = require('node:vm');
  const ctx = vm.createContext({});
  const code = require('node:fs').readFileSync(path.join(WEB, 'work-queue-adapter.js'), 'utf8');
  vm.runInContext(code, ctx);
  assert.strictEqual(typeof ctx.featureAdapter.createAdapter, 'function');
});
