const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

// The chain under a checklist row: the page's own chainHtml, taken out of web/index.html and run.
const html = fs.readFileSync(path.join(__dirname, '..', 'web', 'index.html'), 'utf8');
const source = html.match(/^function chainHtml\(state\)\{[\s\S]*?^ {2}return `<ol[^\n]*$/m);
const chainHtml = vm.runInNewContext(`(${source && source[0]})`, { esc: (s) => String(s).replace(/</g, '&lt;') });

test('a chain lists its earlier steps and then this task as the last step', () => {
  const out = chainHtml({ state: 'queued', chain: [{ id: 'a', title: 'First <x>', state: 'merged' }, { id: 'b', title: 'Second', state: 'review' }] });
  const rows = [...out.matchAll(/<li[^>]*>(.*?)<\/li>/g)].map((m) => m[1]);
  assert.deepStrictEqual(rows, ['First &lt;x> <span class="tag">merged</span>', 'Second <span class="tag">review</span>', 'This task, the last step <span class="tag">queued</span>']);
});

test('a task without a chain shows nothing', () => {
  assert.strictEqual(chainHtml({ state: 'queued' }), '');
  assert.strictEqual(chainHtml(undefined), '');
});

test('the checklist row draws the chain of its filed task', () => {
  assert.ok(html.includes('${chainHtml(taskStates[i.id])}<br><small>task '));
});
