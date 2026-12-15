// The Repo button shows 'Opening...' and is disabled while the repo chooser loads, then goes back (friction 2429, the Repo button wait).
// The handler source is cut out of web/index.html and run with fakes.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('async function openRepoChooser()');
const end = html.indexOf("$('bRepo').onclick=openRepoChooser;");
assert.ok(start > 0 && end > start, 'openRepoChooser is in index.html');
const source = html.slice(start, end);

async function run(repoChooser) {
  const b = { textContent: 'Choose repo', disabled: false };
  const toasts = [], seen = [];
  const sandbox = { $: () => b, toast: (m) => toasts.push(m), repoChooser: async () => { seen.push({ text: b.textContent, disabled: b.disabled }); await repoChooser(); } };
  vm.createContext(sandbox);
  vm.runInContext(source + '; this.go = openRepoChooser;', sandbox);
  await sandbox.go();
  return { b, toasts, seen };
}

test('while the chooser loads the button says Opening... and is disabled, then it is restored', async () => {
  const { b, seen } = await run(async () => {});
  assert.deepStrictEqual(seen, [{ text: 'Opening...', disabled: true }]);
  assert.strictEqual(b.textContent, 'Choose repo');
  assert.strictEqual(b.disabled, false);
});

test('a failed chooser shows the error and still restores the button', async () => {
  const { b, toasts } = await run(async () => { throw new Error('repo list timed out'); });
  assert.deepStrictEqual(toasts, ['repo list timed out']);
  assert.strictEqual(b.textContent, 'Choose repo');
  assert.strictEqual(b.disabled, false);
});

test('the button is wired to the handler', () => {
  assert.ok(html.includes("$('bRepo').onclick=openRepoChooser;"));
});
