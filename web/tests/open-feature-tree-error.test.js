// openFeature in web/index.html: a failed tree fetch shows an escaped error line in #view and rethrows; a good fetch shows the feature.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const WEB = path.join(__dirname, '..');
const src = fs.readFileSync(path.join(WEB, 'index.html'), 'utf8');
const start = src.indexOf('async function openFeature(');
const end = src.indexOf('let openSeq=0;');
if (start < 0 || end < 0 || end < start) throw new Error('openFeature not found in web/index.html');
const BODY = src.slice(start, end);

const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// Build a fresh page: each element is a plain object with innerHTML and style.
function makePage(apiImpl) {
  const els = {};
  const el = id => els[id] || (els[id] = { id, innerHTML: '', textContent: '', style: {}, className: '', dataset: {}, classList: { toggle() {} } });
  const ctx = {
    $: el,
    esc,
    cur: null,
    api: apiImpl,
    showDetail() {},
    refreshCrit() {},
    renderList() {},
    clearMain() {},
    showButtons() {},
    refreshRepo: async () => {},
    // Stand-in for openFile: the real one renders the file; here it just writes feature content.
    openFile: async () => { el('view').innerHTML = '<p>feature content</p>'; }
  };
  const openFeature = vm.runInNewContext(BODY + '\n;openFeature', ctx);
  return { openFeature, view: () => el('view').innerHTML };
}

test('a failed tree fetch writes an error line into #view and rethrows', async () => {
  const page = makePage(async () => { throw new Error('404 not found'); });
  await assert.rejects(page.openFeature('alpha'), /404 not found/);
  const v = page.view();
  assert.ok(v.length > 0, 'view is not empty');
  assert.ok(v.includes('could not be opened'), 'view names the failure');
  assert.ok(v.includes('404 not found'), 'view carries the error message');
});

test('an error message with <b> is shown as escaped literal text', async () => {
  const page = makePage(async () => { throw new Error('404 <b>missing</b>'); });
  await assert.rejects(page.openFeature('alpha'), /missing/);
  const v = page.view();
  assert.ok(v.includes('404 &lt;b&gt;missing&lt;/b&gt;'), 'angle brackets are escaped');
  assert.ok(!v.includes('<b>missing'), 'no real <b> element in view');
});

test('a resolving tree fetch opens the default file and does not show the error', async () => {
  const page = makePage(async () => [{ path: 'checklist.md', words: 3 }]);
  await page.openFeature('alpha');
  const v = page.view();
  assert.ok(v.includes('feature content'), 'feature content is shown');
  assert.ok(!v.includes('could not be opened'), 'no error line');
});
