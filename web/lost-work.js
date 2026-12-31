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
  const api = { LOST_WORK, isLostWork, lostWorkTag, stateText, refileButton };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.lostWork = api;
})(typeof window !== 'undefined' ? window : globalThis);
