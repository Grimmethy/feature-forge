const test = require('node:test');
const assert = require('node:assert');
const { filedMessage, badgeText, errorMessage } = require('../web/filing-confirmation.js');

test('filedMessage lists three filed piece ids in the confirmation', () => {
  const result = {
    pieces: [
      { piece: 'a', status: 'filed', repo: 'r', task: '1a' },
      { piece: 'b', status: 'filed', repo: 'r', task: '1b' },
      { piece: 'c', status: 'filed', repo: 'r', task: '1c' },
    ],
  };
  assert.strictEqual(filedMessage(result), 'Filed: 3 pieces queued (1a, 1b, 1c)');
});

test('badgeText reflects the given piece count', () => {
  assert.strictEqual(badgeText(1), '1 piece queued');
  assert.strictEqual(badgeText(3), '3 pieces queued');
  assert.strictEqual(badgeText(0), '');
});

test('errorMessage returns the server error text unchanged', () => {
  const text = 'Feature not found: adhoc-x (404)';
  assert.strictEqual(errorMessage({ error: text }), text);
});
