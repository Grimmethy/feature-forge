(function (root) {
  // The tag shown beside a filed task whose work was given up without a merge (server/core/status.py LOST_WORK).
  // state is one entry of the sync answer's `states`: { state, status, reason, lost? }. Anything else gives ''.
  const LOST_WORK = 'lost work: needs rework';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  function isLostWork(state) {
    return !!state && state.state === LOST_WORK;
  }
  function lostWorkTag(state) {
    if (!isLostWork(state)) return '';
    const lost = state.lost && typeof state.lost === 'object' ? state.lost : {};
    const pieces = Number(lost.total) > 0 ? ` (${Number(lost.merged) || 0} of ${Number(lost.total)} pieces merged)` : '';
    return `<span class="tag lost" title="${esc(state.reason || LOST_WORK)}">${esc(LOST_WORK)}${esc(pieces)}</span>`;
  }
  // The plain state text for the task line: lost work gets its own tag, so it is left out of the text.
  function stateText(state) {
    return state && state.state && !isLostWork(state) ? ' · ' + esc(state.state) : '';
  }
  // The Refile button beside a lost-work tag: it asks the server to file new tasks for the unbuilt remainder only (POST .../refile).
  // itemId is the checklist item ('FF-1'); piece is a piece label ('1c') or '' for the item itself. Anything that is not lost work gets ''.
  function refileButton(state, itemId, piece) {
    if (!isLostWork(state)) return '';
    const unbuilt = state.lost && Array.isArray(state.lost.unbuilt) && state.lost.unbuilt.length ? ` the ${state.lost.unbuilt.length} unbuilt piece(s)` : ' it';
    return `<button class="pbtn" data-refile="${esc(itemId)}" data-refilepiece="${esc(piece || '')}" title="File new tasks for${esc(unbuilt)}, carrying the feature link. Nothing refiles by itself.">Refile</button>`;
  }
  // The 'Not built: requeue' control for an item the server reports as requeueable (status.requeueable === true): a short reason input, the button, and an empty result slot.
  // status is the item's sync state; itemKey is the checklist item ('FF-1'). A missing status or any requeueable value other than true gives null.
  function requeueControl(status, itemKey) {
    if (!status || status.requeueable !== true) return null;
    return `<div class="requeue-row" style="display:flex;flex-wrap:wrap;gap:6px;min-width:0;max-width:100%"><input class="requeue-reason" type="text" maxlength="300" placeholder="Reason" data-requeue-reason="${esc(itemKey)}" style="flex:1 1 160px;min-width:0;max-width:100%"><button class="pbtn" data-requeue="${esc(itemKey)}">Not built: requeue</button><span class="requeue-result" data-requeue-result="${esc(itemKey)}"></span></div>`;
  }
  const api = { LOST_WORK, isLostWork, lostWorkTag, stateText, refileButton, requeueControl };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.lostWork = api;
})(typeof window !== 'undefined' ? window : globalThis);
