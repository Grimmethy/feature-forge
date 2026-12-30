// Critical-state controls tests: client behaviour with a fake fetch, plus
// static checks that index.html wires the controls, badge and status element.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { createCriticalClient } = require('../critical-client.js');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');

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

test('a 200 set resolves ok and posts the feature slot', async () => {
  await withFakeFetch(() => ({ status: 200, body: { type: 'feature', id: 'alpha' } }), async (calls) => {
    const client = createCriticalClient('');
    const res = await client.setCritical('alpha', 'tester');
    assert.equal(res.ok, true);
    assert.equal(res.status, 200);
    assert.equal(calls[0].url, '/api/critical');
    assert.equal(calls[0].init.method, 'POST');
    assert.deepEqual(JSON.parse(calls[0].init.body), { type: 'feature', id: 'alpha', by: 'tester' });
  });
});

test('a 200 clear resolves ok and posts to /api/critical/clear', async () => {
  await withFakeFetch(() => ({ status: 200, body: {} }), async (calls) => {
    const client = createCriticalClient('');
    const res = await client.clearCritical('tester');
    assert.equal(res.ok, true);
    assert.equal(calls[0].url, '/api/critical/clear');
    assert.equal(calls[0].init.method, 'POST');
  });
});

test('a 409 set returns the reason from the body without throwing', async () => {
  await withFakeFetch(() => ({ status: 409, body: { reason: 'slot held by another feature' } }), async () => {
    const client = createCriticalClient('');
    const res = await client.setCritical('alpha', 'tester');
    assert.equal(res.ok, false);
    assert.equal(res.status, 409);
    assert.equal(res.body.reason, 'slot held by another feature');
  });
});

test('getCritical issues exactly one GET /api/critical', async () => {
  await withFakeFetch(() => ({ status: 200, body: { type: null, id: null } }), async (calls) => {
    const client = createCriticalClient('');
    await client.getCritical();
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, '/api/critical');
    assert.equal(calls[0].init.method, 'GET');
  });
});

test('index.html loads the critical client via a script tag', () => {
  assert.ok(html.includes('<script src="critical-client.js"></script>'));
});

test('index.html has Set critical, Clear critical buttons, badge and status element', () => {
  assert.ok(html.includes('id="bSetCrit"'));
  assert.ok(html.includes('id="bClearCrit"'));
  assert.ok(html.includes('id="slotBadge"'));
  assert.ok(html.includes('id="critStatus"'));
});

test('badge condition checks type feature and id against the open slug, without setBy', () => {
  assert.ok(html.includes("c.type==='feature'&&c.id===slug"));
  const seg = html.split('function renderCrit')[1].slice(0, 200);
  assert.ok(!seg.includes('setBy'));
});

test('409 reason is written into the status element and no alert, confirm or prompt is used', () => {
  assert.ok(html.includes('st.textContent=(b&&typeof b===\'object\'&&(b.reason||b.error))'));
  assert.ok(!/alert\(|confirm\(|prompt\(/.test(html));
});

test('controls refetch GET /api/critical after set or clear', () => {
  assert.ok(html.includes("fetch('/api/critical')"));
  assert.ok(html.includes('await refreshCrit(slug);'));
});

// Runtime checks: pull the real critical-slot functions out of index.html and run them against a mocked fetch.
const FAIL_MSG = 'Could not load critical slot. Try again.';
function loadCritRuntime(fetchImpl) {
  const start = html.indexOf('let critState=');
  const end = html.indexOf("$('bSetCrit').onclick");
  const src = html.slice(start, end);
  const els = {};
  const $ = (id) => (els[id] || (els[id] = { style: {}, textContent: '', dataset: {} }));
  const api = new Function('$', 'fetch', 'createCriticalClient', src + '\nreturn { refreshCrit, renderCrit, critAct };')($, fetchImpl, createCriticalClient);
  return { api, els };
}

test('a rejected /api/critical fetch shows the failure message and not the empty slot', async () => {
  const { api, els } = loadCritRuntime(async () => { throw new Error('network down'); });
  await api.refreshCrit('alpha');
  assert.equal(els.critStatus.textContent, FAIL_MSG);
  assert.equal(els.slotBadge.style.display, 'none');
});

test('a non-OK /api/critical status shows the failure message and not the empty slot', async () => {
  const { api, els } = loadCritRuntime(async () => ({ ok: false, status: 500, json: async () => ({}) }));
  await api.refreshCrit('alpha');
  assert.equal(els.critStatus.textContent, FAIL_MSG);
  assert.equal(els.slotBadge.style.display, 'none');
});

test('a 200 with a null body still shows the empty slot and no failure message', async () => {
  const { api, els } = loadCritRuntime(async () => ({ ok: true, status: 200, json: async () => null }));
  await api.refreshCrit('alpha');
  assert.equal(els.critStatus.textContent, '');
  assert.equal(els.slotBadge.style.display, 'none');
});

test('a good read after a failure clears the failure message and shows the slot', async () => {
  let fail = true;
  const { api, els } = loadCritRuntime(async () => {
    if (fail) throw new Error('network down');
    return { ok: true, status: 200, json: async () => ({ type: 'feature', id: 'alpha' }) };
  });
  await api.refreshCrit('alpha');
  assert.equal(els.critStatus.textContent, FAIL_MSG);
  fail = false;
  await api.refreshCrit('alpha');
  assert.equal(els.critStatus.textContent, '');
  assert.equal(els.slotBadge.style.display, '');
});

// critAct runtime: the client uses the global fetch, so swap it in for the call.
async function withGlobalFetch(f, fn) {
  const orig = global.fetch;
  global.fetch = f;
  try { return await fn(); } finally { global.fetch = orig; }
}
function critActHarness(responder) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    const { status, body } = responder(url, init);
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
      text: async () => (body === undefined ? '' : JSON.stringify(body)),
    };
  };
  return { calls, fetchImpl };
}
const isGet = (c) => !c.init || c.init.method === 'GET';
const FEATURE_ALPHA = { type: 'feature', id: 'alpha' };

test('critAct set sends one POST then exactly one refresh GET and leaves status blank', async () => {
  const { calls, fetchImpl } = critActHarness(() => ({ status: 200, body: FEATURE_ALPHA }));
  const { api, els } = loadCritRuntime(fetchImpl);
  await withGlobalFetch(fetchImpl, () => api.critAct('alpha', 'set'));
  assert.equal(calls[0].url, '/api/critical');
  assert.equal(calls[0].init.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].init.body), { type: 'feature', id: 'alpha', by: 'Feature Forge page' });
  assert.equal(calls.filter(isGet).length, 1);
  assert.equal(calls[1].url, '/api/critical');
  assert.equal(calls.length, 2);
  assert.equal(els.critStatus.textContent, '');
});

test('critAct clear sends POST /api/critical/clear then exactly one refresh GET', async () => {
  const { calls, fetchImpl } = critActHarness(() => ({ status: 200, body: {} }));
  const { api } = loadCritRuntime(fetchImpl);
  await withGlobalFetch(fetchImpl, () => api.critAct('alpha', 'clear'));
  assert.equal(calls[0].url, '/api/critical/clear');
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls.filter(isGet).length, 1);
  assert.equal(calls.length, 2);
});

test('critAct 409 puts the server reason text into critStatus, not a generic message', async () => {
  const { fetchImpl } = critActHarness((url, init) => (init && init.method === 'POST'
    ? { status: 409, body: { reason: 'slot held by another feature' } }
    : { status: 200, body: { type: null, id: null } }));
  const { api, els } = loadCritRuntime(fetchImpl);
  await withGlobalFetch(fetchImpl, () => api.critAct('alpha', 'set'));
  assert.equal(els.critStatus.textContent, 'slot held by another feature');
});

test('critAct network rejection during the action shows an error and still refreshes', async () => {
  const { calls, fetchImpl } = critActHarness((url, init) => (init && init.method === 'POST'
    ? { status: 200, body: {} }
    : { status: 200, body: FEATURE_ALPHA }));
  const throwingPost = async (url, init) => {
    if (init && init.method === 'POST') throw new Error('network down');
    return fetchImpl(url, init);
  };
  const { api, els } = loadCritRuntime(throwingPost);
  await withGlobalFetch(throwingPost, () => api.critAct('alpha', 'set'));
  assert.equal(els.critStatus.textContent, 'Error: network down');
  assert.equal(calls.filter(isGet).length, 1);
});
