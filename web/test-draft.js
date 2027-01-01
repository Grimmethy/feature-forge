const assert = require('assert');

// Simulate browser environment
global.document = {
  getElementById: (id) => null,
  createElement: (tag) => ({
    id: '',
    className: '',
    innerHTML: '',
    style: {},
    onclick: null,
    setAttribute: () => {},
    remove: () => {},
    appendChild: () => {},
  }),
  addEventListener: () => {},
};

global.window = {
  matchMedia: () => ({ matches: false }),
};

global.localStorage = {
  store: {},
  getItem: function(key) { return this.store[key] || null; },
  setItem: function(key, value) { this.store[key] = String(value); },
  removeItem: function(key) { delete this.store[key]; },
};

// Load the script
const fs = require('fs');
const html = fs.readFileSync('web/index.html', 'utf8');
const regex = /<script>([\s\S]*?)<\/script>/g;
let match;
let scriptContent = '';
while ((match = regex.exec(html)) !== null) {
  scriptContent = match[1];
}

// Execute the script
eval(scriptContent);

// Test 1: keepDraft stores text when editor differs from saved
console.log('Test 1: keepDraft stores unsaved text');
cur = 'test-feature';
curPath = 'checklist.md';
editing = true;
lastSavedText = 'original text';

// Simulate textarea with different text
const mockEdit = {
  value: 'modified text',
  setSelectionRange: () => {},
  scrollTop: 0,
};
global.$ = (id) => {
  if (id === 'edit') return mockEdit;
  if (id === 'toast') return { textContent: '', classList: { remove: () => {}, add: () => {} }, offsetWidth: 0 };
  return null;
};

const result = keepDraft();
assert(result === true, 'keepDraft should return true on success');
const stored = JSON.parse(localStorage.getItem('ff:test-feature:checklist.md'));
assert(stored.text === 'modified text', 'Stored text should match');
assert(stored.at !== undefined, 'Should have timestamp');
console.log('  PASS');

// Test 2: keepDraft does not store when text matches
console.log('Test 2: keepDraft skips when text matches');
mockEdit.value = 'original text';
lastSavedText = 'original text';
keepDraft();
const stored2 = localStorage.getItem('ff:test-feature:checklist.md');
assert(stored2 === null, 'Should not store when text matches');
console.log('  PASS');

// Test 3: keepDraft returns false on storage failure
console.log('Test 3: keepDraft handles storage failure');
localStorage.setItem = () => { throw new Error('Storage full'); };
mockEdit.value = 'new text';
lastSavedText = 'old text';
const result3 = keepDraft();
assert(result3 === false, 'Should return false on storage failure');
console.log('  PASS');
// Restore localStorage
localStorage.setItem = function(key, value) { this.store[key] = String(value); };

// Test 4: readDraft returns stored text
console.log('Test 4: readDraft returns stored text');
const draft = readDraft();
assert(draft !== null, 'Should return draft');
assert(draft.text === 'modified text', 'Should return stored text');
console.log('  PASS');

// Test 5: readDraft returns null when no draft
console.log('Test 5: readDraft returns null when no draft');
cur = 'nonexistent';
const draft2 = readDraft();
assert(draft2 === null, 'Should return null');
console.log('  PASS');

// Test 6: clearDraft removes stored text
console.log('Test 6: clearDraft removes stored text');
cur = 'test-feature';
curPath = 'checklist.md';
clearDraft();
const stored3 = localStorage.getItem('ff:test-feature:checklist.md');
assert(stored3 === null, 'Should remove draft');
console.log('  PASS');

// Test 7: renderDraftOffer creates offer element
console.log('Test 7: renderDraftOffer creates offer element');
cur = 'test-feature';
curPath = 'checklist.md';
const mockView = {
  insertAdjacentElement: (pos, el) => {
    assert(el.id === 'draftBox', 'Should create draftBox element');
    assert(el.className === 'draft-offer', 'Should have draft-offer class');
  }
};
global.$ = (id) => {
  if (id === 'view') return mockView;
  if (id === 'toast') return { textContent: '', classList: { remove: () => {}, add: () => {} }, offsetWidth: 0 };
  return null;
};
renderDraftOffer();
console.log('  PASS');

// Test 8: draftRestore fills editor and clears draft
console.log('Test 8: draftRestore fills editor and clears draft');
const restoredEdit = {
  value: '',
  setSelectionRange: () => {},
  scrollTop: 0,
};
global.$ = (id) => {
  if (id === 'edit') return restoredEdit;
  if (id === 'draftBox') return { remove: () => {} };
  if (id === 'toast') return { textContent: '', classList: { remove: () => {}, add: () => {} }, offsetWidth: 0 };
  return null;
};
draftRestore();
assert(restoredEdit.value === 'modified text', 'Editor should be filled with stored text');
const stored4 = localStorage.getItem('ff:test-feature:checklist.md');
assert(stored4 === null, 'Draft should be cleared');
console.log('  PASS');

// Test 9: draftDrop removes draft
console.log('Test 9: draftDrop removes draft');
cur = 'test-feature';
curPath = 'checklist.md';
// First store something
localStorage.setItem('ff:test-feature:checklist.md', JSON.stringify({text: 'some text', at: '12:00'}));
const mockBox = { remove: () => {} };
global.$ = (id) => {
  if (id === 'draftBox') return mockBox;
  if (id === 'toast') return { textContent: '', classList: { remove: () => {}, add: () => {} }, offsetWidth: 0 };
  return null;
};
draftDrop();
const stored5 = localStorage.getItem('ff:test-feature:checklist.md');
assert(stored5 === null, 'Draft should be removed');
console.log('  PASS');

console.log('\nAll tests passed!');
