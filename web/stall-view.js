(function (root) {
  // Stall colours on the board (owner 2026-12-06, decisions S1-S6). The server sends f.stall = {colour, line, more, piece, detail} or null
  // (server/core/stall.py). Red = a hard stall, yellow = no change for an hour, green = recent activity; a Done feature has no stall.
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  function colour(f) {
    const c = f && f.stall && f.stall.colour;
    return c === 'red' || c === 'yellow' || c === 'green' ? c : '';
  }
  function isStalled(f) { const c = colour(f); return c === 'red' || c === 'yellow'; }
  function barClass(f) { return colour(f) ? 'bar ' + colour(f) : 'bar'; }
  function lineText(f) {
    if (!isStalled(f) || !f.stall.line) return '';
    return f.stall.line + (f.stall.more > 0 ? ' +' + f.stall.more + ' more' : '');
  }
  function lineHtml(f) {
    const t = lineText(f);
    return t ? `<div class="stall ${colour(f)}" data-stall="${esc(f.slug)}" title="Open the feature at the stuck piece">${esc(t)}</div>` : '';
  }
  function stalledCount(features) { return (features || []).filter(isStalled).length; }
  // The note shown at the top of the feature when it was opened from its stall line.
  function noteHtml(f) {
    if (!isStalled(f)) return '';
    const s = f.stall;
    return `<div class="stallnote ${colour(f)}"><b>${esc(lineText(f))}</b>${s.detail ? `<pre>${esc(s.detail)}</pre>` : ''}</div>`;
  }
  const api = { colour, isStalled, barClass, lineText, lineHtml, stalledCount, noteHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.stallView = api;
})(typeof window !== 'undefined' ? window : globalThis);
