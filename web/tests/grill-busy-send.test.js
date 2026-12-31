// Ctrl+Enter in the Grill answer box while the model is still replying: it says so and keeps the text (it used to do nothing and say nothing).
// The handler source is cut out of web/index.html and run with fakes, so the real code is what is tested.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf("$('gtext').addEventListener('keydown'");
const end = html.indexOf('\n', html.indexOf("$('gsend').click()});", start));
assert.ok(start > 0 && end > start, 'the keydown handler is in index.html');
const source = html.slice(start, end);

function run(sendDisabled) {
  const msgs = [];
  const clicks = [];
  let handler = null;
  const gsend = { disabled: sendDisabled, click: () => clicks.push('send') };
  const gtext = { value: 'my answer', addEventListener: (type, fn) => { if (type === 'keydown') handler = fn; } };
  const sandbox = { $: (id) => (id === 'gsend' ? gsend : gtext), gadd: (kind, text) => msgs.push(text) };
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return { msgs, clicks, gtext, press: (ctrlKey, key) => handler({ ctrlKey, key }) };
}

test('Ctrl+Enter while the reply is running says the model is busy and keeps the text', () => {
  const t = run(true);
  t.press(true, 'Enter');
  assert.equal(t.clicks.length, 0);
  assert.equal(t.msgs.length, 1);
  assert.match(t.msgs[0], /still replying/);
  assert.equal(t.gtext.value, 'my answer');
});

test('Ctrl+Enter when the model is idle presses Send and shows no notice', () => {
  const t = run(false);
  t.press(true, 'Enter');
  assert.deepEqual(t.clicks, ['send']);
  assert.deepEqual(t.msgs, []);
});

test('other keys do nothing', () => {
  const t = run(true);
  t.press(false, 'Enter');
  t.press(true, 'a');
  assert.deepEqual(t.clicks, []);
  assert.deepEqual(t.msgs, []);
});
