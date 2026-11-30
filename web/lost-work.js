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
  const api = { LOST_WORK, isLostWork, lostWorkTag, stateText };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.lostWork = api;
})(typeof window !== 'undefined' ? window : globalThis);
