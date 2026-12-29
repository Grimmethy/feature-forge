const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

// Each checklist row carries its 1-based position: data-item-number, shown as the first column.
const html = fs.readFileSync(path.join(__dirname, '..', 'web', 'index.html'), 'utf8');
const source = html.match(/^function checklistHtml\(items\)\{[\s\S]*?^\}$/m);
const checklistHtml = vm.runInNewContext(`(${source && source[0]})`, {
  esc: (s) => String(s),
  checkoffView: { doneNote: () => null },
  actionsHtml: () => '',
  piecesHtml: () => '',
});

test('the checklist rows are numbered 1 through 34 in order', () => {
  const items = Array.from({ length: 34 }, (_, k) => ({ id: `ITEM-${k + 1}`, title: `Item ${k + 1}`, ticked: false, meta: {} }));
  const out = checklistHtml(items);
  const rows = [...out.matchAll(/<div class="row[^"]*" data-item="([^"]*)" data-item-number="(\d+)"><span class="num">(\d+)<\/span>/g)];
  assert.strictEqual(rows.length, 34);
  rows.forEach((m, k) => {
    assert.strictEqual(m[1], `ITEM-${k + 1}`);
    assert.strictEqual(m[2], String(k + 1));
    assert.strictEqual(m[3], String(k + 1));
  });
});
