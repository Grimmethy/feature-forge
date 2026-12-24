/**
 * Checklist item handler for mark done control with undo.
 *
 * Handles user interactions for manually marking checklist items as done
 * when the link rule cannot decide. Provides reason collection, storage,
 * and undo functionality.
 */

const MARK_DONE_TAG = 'marked-done';
const MARK_DONE_DISPLAY_PREFIX = 'marked done by hand:';

/**
 * Open the mark done dialog for a checklist item.
 * @param {string} itemId - The item ID.
 * @param {Function} onSubmit - Callback when dialog is submitted.
 */
function openMarkDoneDialog(itemId, onSubmit) {
  const dialog = document.querySelector(`.mark-done-dialog[data-item-id="${itemId}"]`);
  if (!dialog) {
    console.error(`Mark done dialog not found for item: ${itemId}`);
    return;
  }
  
  // Reset form fields
  const reasonInput = dialog.querySelector('input[name="reason"]');
  const taskIdInput = dialog.querySelector('input[name="taskId"]');
  if (reasonInput) reasonInput.value = '';
  if (taskIdInput) taskIdInput.value = '';
  
  // Show dialog
  dialog.showModal();
  
  // Handle form submission
  const form = dialog.querySelector('form');
  const handleSubmit = (e) => {
    e.preventDefault();
    
    // Get form values directly (more compatible with jsdom)
    const reasonInput = form.querySelector('input[name="reason"]');
    const taskIdInput = form.querySelector('input[name="taskId"]');
    const reason = reasonInput ? reasonInput.value : '';
    const taskId = taskIdInput ? taskIdInput.value : '';
    
    if (!reason || reason.trim() === '') {
      alert('Reason is required');
      return;
    }
    
    onSubmit({ reason: reason.trim(), taskId: taskId || null });
    dialog.close();
  };
  
  // Store handler reference for testing
  form._submitHandler = handleSubmit;
  form.addEventListener('submit', handleSubmit);
}

/**
 * Mark a checklist item as done manually.
 * @param {string} itemId - The item ID.
 * @param {object} options - Mark done options.
 * @param {string} options.reason - Required reason for marking done.
 * @param {string} [options.taskId] - Optional task ID or commit.
 * @param {Function} onUpdate - Callback to update the UI.
 */
function markItemDone(itemId, options, onUpdate) {
  const { reason, taskId } = options;
  
  if (!reason || reason.trim() === '') {
    throw new Error('Reason is required to mark an item as done');
  }
  
  // Create the marked-done tag
  const markedDoneTag = `${MARK_DONE_TAG}: ${reason}`;
  
  // Store in checklist comment (in a real implementation, this would
  // update the actual checklist data structure)
  const checklistItem = document.querySelector(`.checklist-item[data-item-id="${itemId}"]`);
  if (!checklistItem) {
    throw new Error(`Checklist item not found: ${itemId}`);
  }
  
  // Update item state
  checklistItem.dataset.markedDone = 'true';
  checklistItem.dataset.markedDoneReason = reason;
  checklistItem.dataset.markedDoneTaskId = taskId || '';
  checklistItem.dataset.comment = markedDoneTag;
  
  // Update visual state
  const statusEl = checklistItem.querySelector('.item-status');
  if (statusEl) {
    statusEl.className = 'item-status status-marked-done';
    statusEl.textContent = `${MARK_DONE_DISPLAY_PREFIX} ${reason}`;
  }
  
  // Hide mark done button, show undo button
  const markDoneBtn = checklistItem.querySelector('.btn-mark-done');
  const undoBtn = checklistItem.querySelector('.btn-undo-mark-done');
  if (markDoneBtn) markDoneBtn.style.display = 'none';
  if (undoBtn) undoBtn.style.display = '';
  
  if (onUpdate) onUpdate(itemId, { markedDone: true, reason, taskId });
}

/**
 * Undo a manual mark done.
 * @param {string} itemId - The item ID.
 * @param {Function} onUpdate - Callback to update the UI.
 */
function undoMarkDone(itemId, onUpdate) {
  const checklistItem = document.querySelector(`.checklist-item[data-item-id="${itemId}"]`);
  if (!checklistItem) {
    throw new Error(`Checklist item not found: ${itemId}`);
  }
  
  // Remove marked-done state
  checklistItem.dataset.markedDone = 'false';
  delete checklistItem.dataset.markedDoneReason;
  delete checklistItem.dataset.markedDoneTaskId;
  
  // Update visual state
  const statusEl = checklistItem.querySelector('.item-status');
  if (statusEl) {
    statusEl.className = 'item-status';
    statusEl.textContent = '';
  }
  
  // Show mark done button, hide undo button
  const markDoneBtn = checklistItem.querySelector('.btn-mark-done');
  const undoBtn = checklistItem.querySelector('.btn-undo-mark-done');
  if (markDoneBtn) markDoneBtn.style.display = '';
  if (undoBtn) undoBtn.style.display = 'none';
  
  if (onUpdate) onUpdate(itemId, { markedDone: false });
}

module.exports = {
  MARK_DONE_TAG,
  MARK_DONE_DISPLAY_PREFIX,
  openMarkDoneDialog,
  markItemDone,
  undoMarkDone
};
