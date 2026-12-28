// New feature form: Create shows it is working and cannot be pressed twice while the request runs (a slow host once made a duplicate entry).
// The doCreate source is cut out of web/index.html and run with fakes, so the real code is what is tested.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('let creating=false;');
const end = html.indexOf('let simTimer=null');
assert.ok(start > 0 && end > start, 'doCreate is in index.html');
const gStart = html.indexOf('function gErrText(v){');
const gEnd = html.indexOf('\nasync function gstream(', gStart);
assert.ok(gStart > 0 && gEnd > gStart, 'gErrText is in index.html');
const source = html.slice(gStart, gEnd) + '\n' + html.slice(start, end);

function run(post) {
  const go = { disabled: false, textContent: 'Create' };
  const calls = { posts: 0, opened: [], toasts: [] };
  const sandbox = {
    dupInfo: null,
    $: (id) => (id === 'nfgo' ? go : { value: id === 'nt' ? 'Title' : 'Body' }),
    post: (...a) => { calls.posts++; return post(...a); },
    loadLibrary: async () => {},
    openFeature: async (slug) => calls.opened.push(slug),
    toast: (m) => calls.toasts.push(m),
  };
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return { go, calls, doCreate: () => sandbox.doCreate() };
}

test('while the request runs the button is disabled and says Creating..., and a second press posts nothing', async () => {
  let release;
  const t = run(() => new Promise((res) => { release = res; }));
  const first = t.doCreate();
  assert.equal(t.go.disabled, true);
  assert.equal(t.go.textContent, 'Creating...');
  await t.doCreate();
  assert.equal(t.calls.posts, 1);
  release({ slug: 'new-one' });
  await first;
  assert.deepEqual(t.calls.opened, ['new-one']);
});

test('a failed request re-enables the button, restores its text and shows the error', async () => {
  const t = run(async () => { throw new Error('HTTP 500'); });
  await t.doCreate();
  assert.equal(t.go.disabled, false);
  assert.equal(t.go.textContent, 'Create');
  assert.deepEqual(t.calls.toasts, ['HTTP 500']);
  await t.doCreate();
  assert.equal(t.calls.posts, 2);
});
