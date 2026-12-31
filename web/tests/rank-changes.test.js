// Rank-changes client tests: behaviour of fetchRankChanges / undoRankChange
// with a fake fetch, plus the static chip and list renderers.
const test = require('node:test');
const assert = require('node:assert');
const {
  esc,
  fetchRankChanges,
  undoRankChange,
  rankChangesChipHtml,
  rankChangesListHtml,
} = require('../rank-changes.js');

function withFakeFetch(responder, fn) {
  const calls = [];
  const original = global.fetch;
  global.fetch = async (url, init) => {
    calls.push({ url, init });
    const { status, body } = responder(url, init);
    return {
      ok: status >= 200 && status < 300,
      status,
      text: async () => (body === undefined ? '' : JSON.stringify(body)),
    };
  };
  return Promise.resolve(fn(calls)).finally(() => { global.fetch = original; });
}

const sampleRows = [
  { entry_id: 'alpha', old_rank: 3, new_rank: 1, old_index: 2, reason: 'pinned', event: 'pin', at: '2026-01-01T00:00:00' },
  { entry_id: 'beta', old_rank: 5, new_rank: 2, old_index: 4, reason: 'manual', event: 'move', at: '2026-01-01T01:00:00' },
];

const sampleTitles = {
  oldTitle: 'old',
  newTitle: 'new',
  reasonTitle: 'reason',
  eventTitle: 'event',
  atTitle: 'at',
  undoLabel: 'Undo',
};

test('fetchRankChanges issues a GET to /api/rank-changes and returns the body', async () => {
  await withFakeFetch(() => ({ status: 200, body: sampleRows }), async (calls) => {
    const rows = await fetchRankChanges();
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, '/api/rank-changes');
    assert.equal(calls[0].init.method, 'GET');
    assert.equal(calls[0].init.headers['Content-Type'], undefined);
    assert.deepEqual(rows, sampleRows);
  });
});

test('fetchRankChanges throws when the server returns non-2xx', async () => {
  await withFakeFetch(() => ({ status: 500, body: { error: 'internal' } }), async () => {
    await assert.rejects(fetchRankChanges(), /internal/);
  });
});

test('undoRankChange issues a POST to /api/rank-changes/undo with the entry body', async () => {
  await withFakeFetch(() => ({ status: 200, body: { status: 'success' } }), async (calls) => {
    const res = await undoRankChange({ entry_id: 'alpha', old_rank: 3, old_index: 2 });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, '/api/rank-changes/undo');
    assert.equal(calls[0].init.method, 'POST');
    assert.equal(calls[0].init.headers['Content-Type'], 'application/json');
    assert.deepEqual(JSON.parse(calls[0].init.body), {
      entry_id: 'alpha',
      old_rank: 3,
      old_index: 2,
    });
    assert.equal(res.ok, true);
  });
});

test('undoRankChange returns the server body on a non-2xx response', async () => {
  await withFakeFetch(() => ({ status: 409, body: { status: 'error', error: 'slot held' } }), async () => {
    const res = await undoRankChange({ entry_id: 'alpha', old_rank: 3, old_index: 2 });
    assert.equal(res.ok, false);
    assert.equal(res.status, 409);
    assert.equal(res.body.error, 'slot held');
  });
});

test('rankChangesChipHtml: empty list returns plain text with no button', () => {
  const html = rankChangesChipHtml([]);
  assert.ok(!html.includes('<button'));
  assert.ok(html.includes('no rank changes today'));
});

test('rankChangesChipHtml: two rows returns a button with the count', () => {
  const html = rankChangesChipHtml(sampleRows);
  assert.ok(html.includes('<button'));
  assert.ok(html.includes('2 rank changes today'));
});

test('rankChangesListHtml: each row contains entry_id, rank arrow, reason, event, and Undo button', () => {
  const html = rankChangesListHtml(sampleRows, sampleTitles);
  assert.ok(html.includes(esc('alpha')));
  assert.ok(html.includes(esc('beta')));
  assert.ok(html.includes('3 &rarr; 1'));
  assert.ok(html.includes('5 &rarr; 2'));
  assert.ok(html.includes('reason: pinned'));
  assert.ok(html.includes('event: pin'));
  assert.ok(html.includes('data-entry="alpha"'));
  assert.ok(html.includes('data-entry="beta"'));
  assert.ok(html.includes('>Undo<'));
});

test('rankChangesListHtml: a title containing <b> is HTML-escaped', () => {
  const html = rankChangesListHtml(
    [{ entry_id: '<b>x</b>', old_rank: 1, new_rank: 2, reason: 'r', event: 'e', at: 't' }],
    sampleTitles,
  );
  assert.ok(!html.includes('<b>x</b>'));
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'));
});

test('esc: encodes the five sensitive characters', () => {
  assert.strictEqual(esc('<>&"\''), '&lt;&gt;&amp;&quot;&#39;');
  assert.strictEqual(esc(null), '');
  assert.strictEqual(esc(undefined), '');
});
