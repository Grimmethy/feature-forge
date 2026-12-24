import { test } from 'node:test';
import assert from 'node:assert/strict';
import { normaliseProposalLabels } from '../src/grill/proposal-labels.js';

const LABELS = ['Failure states:', 'Trigger:', 'ACCEPTANCE:', 'P-22:', 'Milestone 1:'];

const BODY =
  'Summary of the proposal. Failure states: rejects bad input. Trigger: user submits. ' +
  'ACCEPTANCE: output is stable. P-22: labels come from config. Milestone 1: first cut.';

test('inserts a line break before each label that is not at a line start', () => {
  const out = normaliseProposalLabels(BODY, LABELS);
  const lines = out.split('\n');
  for (const label of LABELS) {
    assert.ok(lines.slice(1).some((line) => line.startsWith(label)), `${label} should start a line`);
  }
});

test('changes no characters other than inserted line breaks', () => {
  const out = normaliseProposalLabels(BODY, LABELS);
  assert.equal(out.replace(/\s/g, ''), BODY.replace(/\s/g, ''));
});

test('leaves the body unchanged when no label occurs', () => {
  assert.equal(normaliseProposalLabels('plain text only', LABELS), 'plain text only');
});

test('drops empty and non-string labels', () => {
  assert.equal(normaliseProposalLabels('a Trigger: b', ['', 42, null]), 'a Trigger: b');
});

test('throws TypeError for a non-string body', () => {
  assert.throws(() => normaliseProposalLabels(null, LABELS), TypeError);
});
