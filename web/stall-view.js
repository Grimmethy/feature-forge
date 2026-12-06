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
  // Owner 2026-12-06 (FF-2): a green card says what merged last and how long ago. lastMerge = {label, title, at (epoch s)} or null.
  function ageText(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    if (s < 3600) return Math.floor(s / 60) + 'm';
    if (s < 86400 * 2) return Math.floor(s / 3600) + 'h';
    return Math.floor(s / 86400) + 'd';
  }
  function mergeText(f, nowSeconds) {
    if (colour(f) !== 'green') return '';
    const m = f.stall.lastMerge;
    if (!m) return 'Nothing merged yet';
    const now = nowSeconds === undefined ? Date.now() / 1000 : nowSeconds;
    return 'Last merged: ' + m.label + ' ' + m.title + ' · ' + ageText(now - m.at);
  }
  function lineText(f) {
    if (!isStalled(f) || !f.stall.line) return '';
    return f.stall.line + (f.stall.more > 0 ? ' +' + f.stall.more + ' more' : '');
  }
  function lineHtml(f, nowSeconds) {
    const t = lineText(f);
    if (t) return `<div class="stall ${colour(f)}" data-stall="${esc(f.slug)}" title="Open the feature at the stuck piece">${esc(t)}</div>`;
    const m = mergeText(f, nowSeconds);
    if (!m) return '';
    // The age must stay visible on a narrow card (owner asked for "how long ago"): only the title part is cut with an ellipsis.
    const cut = m.lastIndexOf(' · ');
    if (cut < 0) return `<div class="stall green" title="The newest merge of this feature"><span class="t">${esc(m)}</span></div>`;
    return `<div class="stall green" title="${esc(m)}"><span class="t">${esc(m.slice(0, cut))}</span><span class="a">${esc(m.slice(cut))}</span></div>`;
  }
  function stalledCount(features) { return (features || []).filter(isStalled).length; }
  // The note shown at the top of the feature when it was opened from its stall line.
  function noteHtml(f) {
    if (!isStalled(f)) return '';
    const s = f.stall;
    return `<div class="stallnote ${colour(f)}"><b>${esc(lineText(f))}</b>${s.detail ? `<pre>${esc(s.detail)}</pre>` : ''}</div>`;
  }
  const api = { colour, isStalled, barClass, lineText, mergeText, lineHtml, stalledCount, noteHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.stallView = api;
})(typeof window !== 'undefined' ? window : globalThis);
