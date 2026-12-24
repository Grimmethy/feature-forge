const test = require('node:test');
const assert = require('node:assert');
const v = require('../web/prior-art-view.js');

const done = {
  state: 'done', message: '1 of 2 use/adapt result(s) wait for an adopt-or-build answer.', searched: '2026-12-06', queries: 3, total: 4,
  counts: { use: 1, adapt: 1, learn: 1, ignore: 1 }, error: null, failures: ['labelling (failed: GPU busy)'],
  adopt: [
    { key: 'https://github.com/a/b', name: 'a/b', url: 'https://github.com/a/b', label: 'use', license: 'MIT', stars: 5, reason: 'fits <well>', answer: { answer: 'adopt', ownerReason: 'yes' } },
    { key: '/media/x', name: 'x', url: '/media/x', label: 'adapt', license: 'none', stars: null, reason: 'local', answer: null },
  ],
  others: [{ name: 'z', url: 'https://www.npmjs.com/package/z', label: 'learn', license: 'MIT', stars: 0, reason: '' }], othersTotal: 2,
};

test('panel shows answered results as answered and open ones with Adopt/Build controls, escaped', () => {
  const html = v.panelHtml(done);
  assert.match(html, /data-answered="adopt"/);
  assert.match(html, /data-pa-key="\/media\/x"/);
  assert.match(html, /data-pa-answer="adopt"/);
  assert.match(html, /data-pa-answer="build"/);
  assert.ok(!html.includes('fits <well>'));
  assert.match(html, /fits &lt;well&gt;/);
  assert.match(html, /first 1 shown/);
  assert.match(html, /labelling \(failed: GPU busy\)/);
});

test('failed and error states never say nothing found; summary only when there was a search', () => {
  for (const state of ['failed', 'error']) {
    const html = v.panelHtml({ state, message: state === 'failed' ? 'The search failed: retry the search before building.' : 'x', counts: {}, adopt: [], others: [], othersTotal: 0, failures: [] });
    assert.ok(!/nothing found/i.test(html));
    assert.match(html, /pa-state red/);
  }
  assert.strictEqual(v.summaryHtml({ state: 'no-search' }), '');
  assert.match(v.summaryHtml(done), /data-pa-open/);
});

test('Proposals list: rows carry their feature slug for the answer, waiting shown only while unanswered', () => {
  const rows = [
    { slug: 'beta', title: 'Beta feature', key: 'https://github.com/b/one', name: 'b/one', url: 'https://github.com/b/one', label: 'adapt', reason: 'close', question: 'Adopt or build `b/one`?', waiting: true, answer: null },
    { slug: 'alpha', title: 'Alpha', key: 'https://github.com/a/one', name: 'a/one', url: 'https://github.com/a/one', label: 'use', reason: 'x', question: 'q', waiting: true, answer: { answer: 'build', ownerReason: '' } },
  ];
  const html = v.proposalsHtml(rows);
  assert.match(html, /data-pa-props="2"/);
  assert.match(html, /1 waiting on your answer, 1 answered/);
  assert.match(html, /data-pa-slug="beta"/);
  assert.ok(!/data-pa-slug="alpha"/.test(html));
  assert.strictEqual((html.match(/waiting on your answer<\/b>/g) || []).length, 1);
  assert.match(html, /class="pa-feature" data-s="beta"/);
  assert.match(v.proposalsHtml([]), /No use or adapt result/);
  assert.ok(!/data-pa-slug/.test(v.answerHtml({ key: 'k', answer: null })));
});

test('Search now is on the panel in every state, with the run state under it; the batch line counts and names failures', () => {
  const base = { message: 'm', counts: {}, adopt: [], others: [], othersTotal: 0, failures: [] };
  for (const state of ['no-search', 'failed', 'error', 'nothing-found', 'done']) {
    assert.match(v.panelHtml({ ...base, state }), /<button class="primary" data-pa-search="1">Search now<\/button>/);
  }
  const html = v.panelHtml({ ...base, state: 'no-search', run: { state: 'running', message: 'Search <running>.' } });
  assert.match(html, /data-pa-run="running">Search &lt;running&gt;\./);
  assert.match(v.runHtml({ state: 'failed', message: 'x' }), /class="warn"/);
  assert.strictEqual(v.runHtml({ state: 'idle', message: '' }), '');
  assert.strictEqual(v.batchHtml({ total: 0 }), '');
  const line = v.batchHtml({ total: 3, finished: 1, running: 'b<', queued: 1, failed: [{ slug: 'a', reason: 'r' }] });
  assert.match(line, /data-pa-batch="running">Searched 1 of 3 · running: b&lt;/);
  assert.match(line, /1 failed: a/);
  assert.match(v.batchHtml({ total: 1, finished: 1, running: null, queued: 0, failed: [] }), /data-pa-batch="done"/);
});
