// New feature form: similar-features list while typing.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const simStart = html.indexOf('let simTimer');
const simEnd = html.indexOf('async function runSearch(){');
const simSource = simStart >= 0 && simEnd > simStart ? html.slice(simStart, simEnd) : '';

function loadWiring() {
  const els = {};
  const $ = (id) => {
    if (!els[id]) {
      els[id] = {
        id, value: '', hidden: false, listeners: {}, children: [],
        addEventListener(ev, fn) { this.listeners[ev] = fn; },
        replaceChildren(...c) { this.children = c; },
        append(...c) { this.children.push(...c); },
      };
    }
    return els[id];
  };
  const timers = { armed: [], cleared: [] };
  let nextId = 1;
  const apiCalls = [];
  let apiResult = { features: [] };
  const ctx = {
    $,
    setTimeout: (fn, ms) => { const id = nextId++; timers.armed.push({ id, fn, ms }); return id; },
    clearTimeout: (id) => { timers.cleared.push(id); },
    api: async (url) => { apiCalls.push(url); return apiResult; },
    openFeature() {},
    document: { createElement: () => ({ children: [], append(...c) { this.children.push(...c); } }) },
  };
  vm.createContext(ctx);
  vm.runInContext(simSource + '\nwireSimilar();', ctx);
  return { $, timers, apiCalls, setApiResult: (r) => { apiResult = r; } };
}

test('similar container sits between #nr and the Create div in newForm()', () => {
  const nf = html.slice(html.indexOf('function newForm(){'), html.indexOf('async function runSearch(){'));
  const nrAt = nf.indexOf('id="nr"');
  const simAt = nf.indexOf('id="similar"');
  const createAt = nf.indexOf('Create</button>');
  assert.ok(nrAt >= 0 && simAt > nrAt && createAt > simAt, 'order is #nr, #similar, Create');
});

test('index.html adds no setInterval', () => {
  assert.doesNotMatch(html, /setInterval/);
});

test('input handler clears the pending timer before arming a 300ms timeout; fetch does not re-arm', () => {
  const clr = simSource.indexOf('clearTimeout(simTimer)');
  const arm = simSource.indexOf('setTimeout(fetchSimilar,300)');
  assert.ok(clr >= 0 && arm > clr, 'clearTimeout precedes setTimeout(fetchSimilar,300)');
  const fetchBody = simSource.slice(simSource.indexOf('async function fetchSimilar'));
  assert.ok(!fetchBody.includes('setTimeout'), 'fetchSimilar does not call setTimeout');
});

test('similar-list code never uses innerHTML', () => {
  assert.ok(simSource.length > 0, 'similar block found');
  assert.doesNotMatch(simSource, /innerHTML/);
});

test('each keystroke cancels the pending timer and arms a new 300ms one', () => {
  const env = loadWiring();
  env.$('nt').value = 'D'; env.$('nt').listeners.input();
  env.$('nt').value = 'Da'; env.$('nt').listeners.input();
  assert.equal(env.timers.armed.length, 2);
  assert.ok(env.timers.cleared.includes(env.timers.armed[0].id));
  assert.equal(env.timers.armed[1].ms, 300);
});

test('clearing both fields hides #similar and cancels the pending timer', () => {
  const env = loadWiring();
  env.$('nt').value = 'Dark mode';
  env.$('nt').listeners.input();
  env.$('nt').value = '';
  env.$('nt').listeners.input();
  assert.equal(env.$('similar').hidden, true);
  assert.ok(env.timers.cleared.includes(env.timers.armed[0].id));
  assert.equal(env.timers.armed.length, 1, 'no new timer armed when cleared');
});

test('results render titles as text and link to the feature', async () => {
  const env = loadWiring();
  env.setApiResult({ features: [{ title: '<b>Dark</b> mode', slug: 'dark-mode', state: 'Done' }] });
  env.$('nt').value = 'dark';
  env.$('nt').listeners.input();
  await env.timers.armed[0].fn();
  assert.ok(env.apiCalls[0].includes('/api/features/similar?title=dark'));
  const box = env.$('similar');
  assert.equal(box.hidden, false);
  const row = box.children.find((c) => c.className === 'sim-row');
  assert.ok(row, 'row rendered');
  const link = row.children.find((c) => c.href === '#');
  assert.equal(link.textContent, '<b>Dark</b> mode');
});
