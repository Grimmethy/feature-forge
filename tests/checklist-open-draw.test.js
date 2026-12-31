const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

// web/index.html is a plain page script, not a module. This test runs the real openFile block from that file
// inside a vm context, with stubbed DOM helpers and a stubbed fetch. No test reaches a server.

function deferred() {
  let res, rej;
  const promise = new Promise((a, b) => { res = a; rej = b; });
  return { promise, res, rej };
}

const flush = async () => { for (let i = 0; i < 5; i++) await new Promise(r => setImmediate(r)); };

function loadPage() {
  const src = fs.readFileSync(path.join(__dirname, '..', 'web', 'index.html'), 'utf8');
  const start = src.indexOf('let openSeq=0;');
  const end = src.indexOf('// Searches run on the server');
  assert.ok(start >= 0 && end > start, 'openFile block not found in web/index.html');
  const apiLine = src.match(/^async function api\(.*$/m);
  assert.ok(apiLine, 'api() not found in web/index.html');
  return { code: src.slice(start, end), apiSrc: apiLine[0] };
}

function makeEnv() {
  const { code, apiSrc } = loadPage();
  const view = {
    innerHTML: '',
    insertAdjacentHTML(pos, s) { if (pos === 'afterbegin') this.innerHTML = s + this.innerHTML; else this.innerHTML += s; },
  };
  const LINE = /<small id="ck-refresh"[^>]*>[^<]*<\/small>/;
  const sync = deferred();
  let ctx;
  const rows = items => {
    const st = vm.runInContext('taskStates', ctx);
    return items.map(i => `${i.id}=${st[i.id] || '?'}`).join(',');
  };
  const held = [];
  let holding = false;
  const routes = url => {
    if (url.includes('/sync')) return sync.promise;
    if (url.endsWith('/checklist')) {
      if (holding) { const d = deferred(); held.push(d); return d.promise; }
      return { json: [{ id: 'T1' }] };
    }
    if (url.includes('/render?')) return { json: { html: '<p>REQ BODY</p>' } };
    return { status: 404, json: { error: 'not found' } };
  };
  const fetchStub = url => Promise.resolve(routes(url)).then(r => ({
    ok: (r.status || 200) < 400,
    status: r.status || 200,
    statusText: '',
    text: async () => JSON.stringify(r.json === undefined ? {} : r.json),
  }));
  function $(id) {
    if (id === 'view') return view;
    if (id === 'ck-refresh') {
      if (!LINE.test(view.innerHTML)) return null;
      return {
        set textContent(t) { view.innerHTML = view.innerHTML.replace(LINE, `<small id="ck-refresh" role="status">${t}</small>`); },
        remove() { view.innerHTML = view.innerHTML.replace(LINE, ''); },
      };
    }
    return { style: {}, textContent: '', className: '' };
  }
  const sb = {
    $, fetch: fetchStub, console,
    document: { querySelectorAll: () => [] },
    esc: s => String(s), toast() {}, loadLibrary: async () => {},
    clearMain() { view.innerHTML = ''; },
    checklistAddForm: () => '<form id="checklist-add-form"><input id="item-title" value=""></form>',
    wireChecklistAdd() {},
    drawChecklist(items) { view.innerHTML = `<div id="msbox"></div><div id="ckrows">ROWS ${rows(items)}</div>`; },
    msDraw() {
      const items = vm.runInContext('msItems', ctx);
      view.innerHTML = view.innerHTML.replace(/<div id="ckrows">[\s\S]*?<\/div>/, `<div id="ckrows">ROWS ${rows(items)}</div>`);
    },
    priorArtView: { summaryHtml: () => '' },
    showPanel() {}, watchSearches() {},
  };
  ctx = vm.createContext(sb);
  vm.runInContext(
    "let cur='F1',curPath=null,taskStates={T1:'running'},msItems=[];\n" +
    "async function post(url, body){const r=await fetch(url,{method:'POST',body:JSON.stringify(body)});return JSON.parse(await r.text())}\n" +
    apiSrc + '\n' + code,
    ctx);
  return {
    openFile: p => vm.runInContext('openFile', ctx)(p),
    view: () => view.innerHTML,
    setView: fn => { view.innerHTML = fn(view.innerHTML); },
    sync, held,
    hold: on => { holding = on; },
  };
}

test('pending sync: rows and the refresh line show before the sync answers', async () => {
  const env = makeEnv();
  await env.openFile('checklist.md');
  const v = env.view();
  assert.ok(v.includes('ROWS T1=running'), v);
  assert.ok(v.includes('Refreshing task states...'), v);
});

test('a sync answer after another file was opened changes nothing', async () => {
  const env = makeEnv();
  await env.openFile('checklist.md');
  await env.openFile('request.md');
  env.sync.res({ json: { states: { T1: 'merged' }, ticked: [] } });
  await flush();
  assert.ok(env.view().includes('REQ BODY'), env.view());
  assert.ok(!env.view().includes('ROWS'), env.view());
});

test('a failed sync keeps the rows and says the states may be old', async () => {
  const env = makeEnv();
  await env.openFile('checklist.md');
  env.sync.rej(new Error('sync down'));
  await flush();
  assert.ok(env.view().includes('ROWS T1=running'), env.view());
  assert.ok(env.view().includes('Task states may be old.'), env.view());
});

test('a sync answer for the open file redraws the rows, drops the line and keeps typed text', async () => {
  const env = makeEnv();
  await env.openFile('checklist.md');
  env.setView(v => v.replace('value=""', 'value="typed text"'));
  env.sync.res({ json: { states: { T1: 'merged' }, ticked: [] } });
  await flush();
  const v = env.view();
  assert.ok(v.includes('ROWS T1=merged'), v);
  assert.ok(!v.includes('Refreshing task states'), v);
  assert.ok(v.includes('value="typed text"'), v);
});

test('a checklist answer from an earlier open is dropped', async () => {
  const env = makeEnv();
  env.hold(true);
  const first = env.openFile('checklist.md');
  env.hold(false);
  await env.openFile('request.md');
  await env.openFile('checklist.md');
  env.held[0].res({ json: [{ id: 'OLD' }] });
  await first;
  await flush();
  const v = env.view();
  assert.ok(v.includes('ROWS T1=running'), v);
  assert.ok(!v.includes('OLD'), v);
});

test('a synced state is still shown when the checklist is opened again', async () => {
  const env = makeEnv();
  await env.openFile('checklist.md');
  env.sync.res({ json: { states: { T1: 'merged' }, ticked: [] } });
  await flush();
  await env.openFile('request.md');
  await env.openFile('checklist.md');
  assert.ok(env.view().includes('ROWS T1=merged'), env.view());
});

test('a sync answer for the open file keeps the add form', async () => {
  const env = makeEnv();
  await env.openFile('checklist.md');
  env.sync.res({ json: { states: { T1: 'merged' }, ticked: [] } });
  await flush();
  assert.ok(env.view().includes('id="checklist-add-form"'), env.view());
});
