// File asks twice (friction row 2360): the first tap shows Confirm and Cancel, only Confirm files. The helper source is cut out of web/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const start = html.indexOf('function fileConfirmHtml(');
const end = html.indexOf('function actionsHtml(');
assert.ok(start > 0 && end > start, 'fileConfirmHtml is in index.html');
const sandbox = { esc: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;') };
vm.createContext(sandbox);
vm.runInContext(html.slice(start, end), sandbox);

test('the confirm box has a Confirm button that files and a Cancel button that does not', () => {
  const h = sandbox.fileConfirmHtml('FF-3', 0);
  assert.match(h, /<button class="primary" data-file="FF-3" data-confirmed="1">Confirm<\/button>/);
  assert.match(h, /<button data-filecancel="FF-3">Cancel<\/button>/);
  assert.doesNotMatch(h.replace(/<button class="primary" data-file="FF-3" data-confirmed="1">/, ''), /data-file=/);
});

test('the box says how many pieces will be filed, or that it is one item', () => {
  assert.match(sandbox.fileConfirmHtml('FF-3', 5), /File 5 pieces\?/);
  assert.match(sandbox.fileConfirmHtml('FF-3', 0), /File this item\?/);
  assert.match(sandbox.fileConfirmHtml('FF-3', 1), /File this item\?/);
});

test('the item id is escaped', () => {
  assert.doesNotMatch(sandbox.fileConfirmHtml('"><b>', 0), /"><b>/);
});

test('the File row button carries the unfiled piece count the box reads', () => {
  assert.match(html, /data-file="\$\{esc\(i\.id\)\}" data-n="\$\{i\.pieceUnfiled\|\|0\}"/);
});

test('the first tap on File only shows the box; a confirmed tap or the chain button goes on to file', () => {
  assert.match(html, /if\(fb&&!fb\.dataset\.confirmed&&!fb\.dataset\.chain\)\{fb\.outerHTML=fileConfirmHtml\(fb\.dataset\.file,\+fb\.dataset\.n\|\|0\);return\}/);
});

test('Cancel redraws the checklist without filing', () => {
  assert.match(html, /const fc=ev\.target\.closest\('\[data-filecancel\]'\);\s*if\(fc\)\{try\{await openFile\('checklist\.md'\)\}/);
});

test('no native dialog is left in the page script', () => {
  assert.doesNotMatch(html, /\b(?:window\.)?(?:confirm|prompt|alert)\(/);
});
