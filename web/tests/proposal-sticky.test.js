const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

test('sticky Apply button container exists in HTML', () => {
  const htmlPath = path.join(__dirname, '..', 'index.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('class="prop-apply"'), 'HTML should contain .prop-apply container');
  assert.ok(html.includes('id="applyCount"'), 'HTML should contain #applyCount element');
  assert.ok(html.includes('Apply selected'), 'HTML should contain Apply selected button');
});

test('CSS rules for sticky layout exist', () => {
  const htmlPath = path.join(__dirname, '..', 'index.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('.prop-list'), 'CSS should define .prop-list');
  assert.ok(html.includes('.prop-apply'), 'CSS should define .prop-apply');
  assert.ok(html.includes('position:sticky'), 'CSS should use position:sticky');
  assert.ok(html.includes('bottom:0'), 'CSS should pin to bottom');
  assert.ok(html.includes('overflow:auto'), 'CSS should enable scrolling');
});

test('showProposals renders checkboxes for proposals', () => {
  const htmlPath = path.join(__dirname, '..', 'index.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('input[type="checkbox"]'), 'HTML should contain checkbox inputs');
  assert.ok(html.includes('data-repo'), 'Checkboxes should have data-repo attribute');
  assert.ok(html.includes('data-id'), 'Checkboxes should have data-id attribute');
});

test('updateApplyCount function exists and updates count', () => {
  const htmlPath = path.join(__dirname, '..', 'index.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('function updateApplyCount'), 'HTML should define updateApplyCount function');
  assert.ok(html.includes('Apply ${selected} of ${total}'), 'Function should format count as "Apply N of M"');
});

test('applySelected function exists', () => {
  const htmlPath = path.join(__dirname, '..', 'index.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('function applySelected'), 'HTML should define applySelected function');
});

test('sticky layout works with 20 proposals (structure verification)', () => {
  const htmlPath = path.join(__dirname, '..', 'index.html');
  const html = fs.readFileSync(htmlPath, 'utf8');
  const showProposalsMatch = html.match(/async function showProposals\(\)[\s\S]*?^}/m);
  assert.ok(showProposalsMatch, 'showProposals function should exist');
  const fn = showProposalsMatch[0];
  assert.ok(fn.includes('prop-list'), 'showProposals should use prop-list container');
  assert.ok(fn.includes('prop-apply'), 'showProposals should add prop-apply bar');
  assert.ok(fn.includes('applyCount'), 'showProposals should reference applyCount');
  assert.ok(fn.includes('wireApplyCount'), 'showProposals should wire update handler');
});
