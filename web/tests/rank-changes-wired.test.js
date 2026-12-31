'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const tag = '<script src="rank-changes.js"></script>';
const inlineStart = '<script>\nconst $=';

test('index.html loads rank-changes.js as a script tag', () => {
  assert.ok(html.includes(tag), 'rank-changes.js script tag is present');
});

test('the rank-changes script loads before the inline page script', () => {
  const tagAt = html.indexOf(tag);
  const inlineAt = html.indexOf(inlineStart);
  assert.ok(inlineAt > 0, 'inline page script found');
  assert.ok(tagAt > 0 && tagAt < inlineAt, 'tag precedes the inline script');
});

test('the rank-changes chip container sits above #filters', () => {
  const chipAt = html.indexOf('id="rank-changes-chip"');
  const filtersAt = html.indexOf('<div id="filters"></div>');
  assert.ok(chipAt > 0 && filtersAt > 0, 'chip container and #filters both present');
  assert.ok(chipAt < filtersAt, 'chip container precedes #filters');
});
