const test = require('node:test');
const assert = require('node:assert');
const { MARK_DONE_TAG, MARK_DONE_DISPLAY_PREFIX, markItemDone, undoMarkDone } = require('../src/ui/item.js');

// Simple DOM mock for testing
class MockElement {
  constructor(tagName = 'div') {
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.style = {};
    this.className = '';
    this.textContent = '';
    this._querySelectorResults = new Map();
  }

  querySelector(selector) {
    // Return from mock results if available
    if (this._querySelectorResults.has(selector)) {
      return this._querySelectorResults.get(selector);
    }
    // Default: return null
    return null;
  }

  setQuerySelectorResult(selector, element) {
    this._querySelectorResults.set(selector, element);
  }

  setAttribute(name, value) {
    this.dataset[name] = value;
  }

  getAttribute(name) {
    return this.dataset[name] || null;
  }

  addEventListener(event, handler) {
    // Mock: store handler
  }

  removeEventListener(event, handler) {
    // Mock: no-op
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }
}

// Create a mock document and set it as global
const mockDocument = {
  elements: new Map(),
  
  querySelector(selector) {
    // Parse data-item-id from selector
    const match = selector.match(/data-item-id="([^"]+)"/);
    if (match) {
      return this.elements.get(match[1]) || null;
    }
    return null;
  },

  createElement(tagName) {
    return new MockElement(tagName);
  },

  body: {
    appendChild(el) {
      // Mock
    }
  }
};

// Set as global document for the implementation
global.document = mockDocument;

// Helper to create a checklist item with proper structure
function createChecklistItem(itemId) {
  const item = new MockElement('div');
  item.dataset = {};
  
  const content = new MockElement('div');
  content.className = 'item-content';
  
  const status = new MockElement('span');
  status.className = 'item-status';
  status.textContent = '';
  content.appendChild(status);
  
  const actions = new MockElement('div');
  actions.className = 'item-actions';
  
  const markDoneBtn = new MockElement('button');
  markDoneBtn.className = 'btn-mark-done';
  markDoneBtn.style = {};
  actions.appendChild(markDoneBtn);
  
  const undoBtn = new MockElement('button');
  undoBtn.className = 'btn-undo-mark-done';
  undoBtn.style = {};
  undoBtn.style.display = 'none';
  actions.appendChild(undoBtn);
  
  item.appendChild(content);
  item.appendChild(actions);
  
  // Set up querySelector to return proper elements
  item.setQuerySelectorResult('.item-status', status);
  item.setQuerySelectorResult('.btn-mark-done', markDoneBtn);
  item.setQuerySelectorResult('.btn-undo-mark-done', undoBtn);
  
  mockDocument.elements.set(itemId, item);
  return item;
}

test('marks item with reason and stores marked-done tag', () => {
  const itemId = 'test-item-1';
  createChecklistItem(itemId);
  
  const onUpdate = (id, state) => {
    // Verify update callback is called
    assert.strictEqual(id, itemId);
    assert.strictEqual(state.markedDone, true);
  };
  
  markItemDone(itemId, { reason: 'Test reason', taskId: 'TASK-123' }, onUpdate);
  
  const item = mockDocument.elements.get(itemId);
  assert.ok(item);
  assert.strictEqual(item.dataset.markedDone, 'true');
  assert.strictEqual(item.dataset.markedDoneReason, 'Test reason');
  assert.strictEqual(item.dataset.markedDoneTaskId, 'TASK-123');
  assert.strictEqual(item.dataset.comment, 'marked-done: Test reason');
  
  const statusEl = item.querySelector('.item-status');
  assert.strictEqual(statusEl.textContent, 'marked done by hand: Test reason');
  assert.ok(statusEl.className.includes('status-marked-done'));
});

test('rejects empty reason', () => {
  const itemId = 'test-item-2';
  createChecklistItem(itemId);
  
  assert.throws(() => {
    markItemDone(itemId, { reason: '', taskId: null });
  }, /Reason is required/);
  
  assert.throws(() => {
    markItemDone(itemId, { reason: '   ', taskId: null });
  }, /Reason is required/);
});

test('handles optional taskId', () => {
  const itemId = 'test-item-3';
  createChecklistItem(itemId);
  
  markItemDone(itemId, { reason: 'Test reason', taskId: null });
  
  const item = mockDocument.elements.get(itemId);
  assert.strictEqual(item.dataset.markedDoneTaskId, '');
  assert.strictEqual(item.dataset.comment, 'marked-done: Test reason');
});

test('handles missing taskId gracefully', () => {
  const itemId = 'test-item-4';
  createChecklistItem(itemId);
  
  markItemDone(itemId, { reason: 'Test reason' });
  
  const item = mockDocument.elements.get(itemId);
  assert.strictEqual(item.dataset.markedDoneTaskId, '');
});

test('undoes mark done and reverts to open', () => {
  const itemId = 'test-item-5';
  createChecklistItem(itemId);
  
  // First mark as done
  markItemDone(itemId, { reason: 'Test reason', taskId: 'TASK-123' });
  
  const onUpdate = (id, state) => {
    assert.strictEqual(id, itemId);
    assert.strictEqual(state.markedDone, false);
  };
  
  // Then undo
  undoMarkDone(itemId, onUpdate);
  
  const item = mockDocument.elements.get(itemId);
  assert.strictEqual(item.dataset.markedDone, 'false');
  assert.strictEqual(item.dataset.markedDoneReason, undefined);
  assert.strictEqual(item.dataset.markedDoneTaskId, undefined);
  
  const statusEl = item.querySelector('.item-status');
  assert.strictEqual(statusEl.textContent, '');
  assert.ok(!statusEl.className.includes('status-marked-done'));
});

test('throws when item not found for markItemDone', () => {
  assert.throws(() => {
    markItemDone('nonexistent-item', { reason: 'Test' });
  }, /Checklist item not found/);
});

test('throws when item not found for undoMarkDone', () => {
  assert.throws(() => {
    undoMarkDone('nonexistent-item');
  }, /Checklist item not found/);
});

test('marked items have distinct visual styling from merged items', () => {
  const itemId = 'test-item-6';
  createChecklistItem(itemId);
  
  markItemDone(itemId, { reason: 'Test reason' });
  
  const item = mockDocument.elements.get(itemId);
  const statusEl = item.querySelector('.item-status');
  
  // Marked done items should have status-marked-done class
  assert.ok(statusEl.className.includes('status-marked-done'));
  
  // The display text should use the marked done prefix
  assert.ok(statusEl.textContent.includes('marked done by hand:'));
  assert.ok(statusEl.textContent.includes('Test reason'));
  
  // Marked done items should not have merged styling
  assert.ok(!statusEl.className.includes('status-merged'));
});

test('MARK_DONE_TAG constant is correct', () => {
  assert.strictEqual(MARK_DONE_TAG, 'marked-done');
});

test('MARK_DONE_DISPLAY_PREFIX constant is correct', () => {
  assert.strictEqual(MARK_DONE_DISPLAY_PREFIX, 'marked done by hand:');
});

test('stores marked-done in checklist comment format', () => {
  const itemId = 'test-item-7';
  createChecklistItem(itemId);
  
  markItemDone(itemId, { reason: 'Fixing bug', taskId: 'commit-abc123' });
  
  const item = mockDocument.elements.get(itemId);
  // Comment should be in format: 'marked-done: <reason>'
  assert.strictEqual(item.dataset.comment, 'marked-done: Fixing bug');
});
