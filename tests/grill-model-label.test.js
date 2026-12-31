const test = require('node:test');
const assert = require('node:assert');
const { renderModelLabel } = require('../web/grill-model-label.js');

test('local lane shows local plus the model name', () => {
  const r = renderModelLabel({ lane: 'local', model: 'ornith:35b' });
  assert.strictEqual(r.label, 'local ornith:35b');
  assert.strictEqual(r.reason, '');
});

test('cloud lane shows cloud lane (claude provider too)', () => {
  assert.strictEqual(renderModelLabel({ lane: 'cloud' }).label, 'cloud lane');
  assert.strictEqual(renderModelLabel({ provider: 'claude', model: 'x' }).label, 'cloud lane');
});

test('a forced choice carries its reason', () => {
  const r = renderModelLabel({ lane: 'cloud', forced: true, reason: 'You chose Cloud lane' });
  assert.strictEqual(r.reason, 'You chose Cloud lane');
});

test('a refusal returns both reasons', () => {
  const r = renderModelLabel({ refused: true, reasons: { local: 'local busy', cloud: 'no cloud lane' } });
  assert.deepStrictEqual(r.reasons, ['local busy', 'no cloud lane']);
  assert.strictEqual(r.label, 'no model available');
  const r2 = renderModelLabel({ refused: true, localReason: 'a', cloudReason: 'b' });
  assert.deepStrictEqual(r2.reasons, ['a', 'b']);
});

test('missing or odd input falls back without throwing', () => {
  for (const v of [undefined, null, 5, 'x', [], {}, { lane: 7, reasons: 3 }]) {
    const r = renderModelLabel(v);
    assert.strictEqual(r.label, 'model unknown');
    assert.deepStrictEqual(r.reasons, []);
  }
});
