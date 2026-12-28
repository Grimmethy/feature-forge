// refreshCrit read-failure tests: run the real refreshCrit/renderCrit source from
// index.html inside a vm context with a mocked fetch and a fake DOM. No network.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('let critState=null;');
const end = html.indexOf('async function critAct(');
assert.ok(start >= 0 && end > start, 'refreshCrit source block found in index.html');
const snippet = html.slice(start, end);

function run(fetchImpl, slug) {
  const els = { critStatus: { textContent: '' }, slotBadge: { style: { display: '' } } };
  const ctx = { fetch: fetchImpl, $: (id) => els[id] };
  vm.createContext(ctx);
  vm.runInContext(snippet + '\nthis.__refresh = refreshCrit;', ctx);
  return ctx.__refresh(slug).then(() => ({ status: els.critStatus.textContent, badge: els.slotBadge.style.display }));
}

function respond(status, body) {
  return async () => ({ ok: status >= 200 && status < 300, status, json: async () => body });
}

test('a rejected fetch shows a read-failure line and hides the badge', async () => {
  const res = await run(async () => { throw new Error('network down'); }, 'alpha');
  assert.ok(res.status.includes('Could not read critical status'));
  assert.equal(res.badge, 'none');
});

test('a non-OK status shows a read-failure line and hides the badge', async () => {
  const res = await run(respond(500, { error: 'boom' }), 'alpha');
  assert.ok(res.status.includes('Could not read critical status'));
  assert.equal(res.badge, 'none');
});

test('a matching feature shows the badge and no status text', async () => {
  const res = await run(respond(200, { type: 'feature', id: 'alpha' }), 'alpha');
  assert.equal(res.badge, '');
  assert.equal(res.status, '');
});

test('a non-matching body shows no badge and no read-failure text', async () => {
  const res = await run(respond(200, { type: 'feature', id: 'other' }), 'alpha');
  assert.equal(res.badge, 'none');
  assert.equal(res.status, '');
});
