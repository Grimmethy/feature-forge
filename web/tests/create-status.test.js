// Feature Forge create flow: the visible #create-status line.
// doCreate and gErrText are cut out of web/index.html and run with stubs, so no server is reached.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');

function slice(from, to) {
  const s = html.indexOf(from);
  const e = html.indexOf(to, s);
  assert.ok(s >= 0 && e > s, 'found ' + from);
  return html.slice(s, e);
}
const doCreateSrc = slice('let creating=false;', 'let simTimer=null');
const gErrSrc = slice('function gErrText(v){', '\nasync function gstream(');

function load({ title, post, openFeature, loadLibrary = async () => {} }) {
  const els = {};
  const $ = (id) => (els[id] = els[id] || { id, value: '', textContent: '', disabled: false });
  $('nt').value = title;
  $('nr').value = 'some request';
  const toasts = [];
  const ctx = { $, post, openFeature, loadLibrary, toast: (m) => toasts.push(m), dupInfo: null };
  vm.createContext(ctx);
  vm.runInContext(gErrSrc + '\n' + doCreateSrc, ctx);
  return { ctx, $, toasts, status: () => $('create-status').textContent };
}

test('index.html has exactly one create-status element with role=status', () => {
  const n = html.split('id="create-status" role="status"').length - 1;
  assert.equal(n, 1);
});

test('success: status starts with "Created " and contains the title, set after openFeature ran', async () => {
  const seen = [];
  let env;
  env = load({
    title: 'Dark mode',
    post: async () => ({ slug: 'dark-mode' }),
    openFeature: async (slug) => { seen.push(['open', slug, env.status()]); },
  });
  await env.ctx.doCreate();
  assert.deepEqual(seen, [['open', 'dark-mode', '']], 'openFeature ran before the status was set');
  const s = env.status();
  assert.ok(s.startsWith('Created '), s);
  assert.ok(s.includes('Dark mode'), s);
  assert.equal(s, 'Created Dark mode');
});

test('failed create: status shows the gErrText formatting of the error and openFeature is not called', async () => {
  let opened = 0;
  const env = load({
    title: 'Dark mode',
    post: async () => { throw new Error('HTTP 500'); },
    openFeature: async () => { opened++; },
  });
  await env.ctx.doCreate();
  assert.equal(env.status(), env.ctx.gErrText(new Error('HTTP 500')));
  assert.equal(env.status(), 'HTTP 500');
  assert.equal(opened, 0);
  assert.ok(!env.status().startsWith('Created '));
});

test('openFeature throwing shows the error, not "Created"', async () => {
  const env = load({
    title: 'Dark mode',
    post: async () => ({ slug: 'dark-mode' }),
    openFeature: async () => { throw new Error('entry boom'); },
  });
  await env.ctx.doCreate();
  assert.equal(env.status(), 'entry boom');
  assert.ok(!env.status().startsWith('Created '));
});

test('a new create clears the previous status at its start', async () => {
  let release;
  const env = load({
    title: 'Dark mode',
    post: () => new Promise((r) => { release = r; }),
    openFeature: async () => {},
  });
  env.$('create-status').textContent = 'old text';
  const p = env.ctx.doCreate();
  assert.equal(env.status(), '', 'cleared before the request resolves');
  release({ slug: 'dark-mode' });
  await p;
  assert.equal(env.status(), 'Created Dark mode');
});

test('the title input listener clears the status (wired in wireSimilar onInput)', () => {
  const onInput = html.slice(html.indexOf('const onInput=()=>{'), html.indexOf('$(\'nt\').addEventListener'));
  assert.ok(onInput.includes("$('create-status')") && onInput.includes("textContent=''"));
});
