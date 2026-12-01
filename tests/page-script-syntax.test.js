const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

// On 2026-12-01 a merge left one closing brace too many in web/index.html's inline script. A syntax error stops the WHOLE script, so the page
// loaded as an empty shell: no feature list, no buttons. Nothing caught it, because no test ever parsed the page's own script.
const WEB = path.join(__dirname, '..', 'web');

test('the inline script of web/index.html is valid JavaScript', () => {
  const html = fs.readFileSync(path.join(WEB, 'index.html'), 'utf8');
  const blocks = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
  assert.ok(blocks.length >= 1, 'the page has an inline script');
  blocks.forEach((code, i) => {
    assert.doesNotThrow(() => new vm.Script(code, { filename: `index.html inline script ${i + 1}` }), `inline script ${i + 1} must parse`);
  });
});

test('every script file in web/ is valid JavaScript', () => {
  for (const name of fs.readdirSync(WEB).filter((f) => f.endsWith('.js'))) {
    assert.doesNotThrow(() => new vm.Script(fs.readFileSync(path.join(WEB, name), 'utf8'), { filename: name }), `${name} must parse`);
  }
});
