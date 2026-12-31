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

// Numbers come from position in the list, so ticked rows must not leave gaps.
test('numbering has no gaps when some rows are ticked', () => {
  const ticked = [false, true, false, true, false];
  const items = ticked.map((t, k) => ({ id: `MIX-${k + 1}`, title: `Mix ${k + 1}`, ticked: t, meta: {} }));
  const out = checklistHtml(items);
  const nums = out.split('data-item-number="').slice(1).map((s) => s.split('"')[0]);
  assert.deepStrictEqual(nums, ['1', '2', '3', '4', '5']);
  const spans = out.split('<span class="num">').slice(1).map((s) => s.split('<')[0]);
  assert.deepStrictEqual(spans, ['1', '2', '3', '4', '5']);
});

// Ids are arbitrary text; the number shown must be the row's position, never the id.
test('each row shows its position, not its id', () => {
  const ids = ['abc', 'x-9', 'zz'];
  const items = ids.map((id) => ({ id, title: id, ticked: false, meta: {} }));
  const out = checklistHtml(items);
  const nums = out.split('data-item-number="').slice(1).map((s) => s.split('"')[0]);
  assert.deepStrictEqual(nums, ['1', '2', '3']);
  const spans = out.split('<span class="num">').slice(1).map((s) => s.split('<')[0]);
  assert.deepStrictEqual(spans, ['1', '2', '3']);
});

// An empty list shows the empty note and no numbered row.
test('an empty checklist renders no numbered rows', () => {
  const out = checklistHtml([]);
  assert.ok(out.includes('No checklist items yet'));
  assert.ok(!out.includes('class="row'));
  assert.ok(!out.includes('class="num"'));
});
