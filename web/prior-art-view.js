(function (root) {
  // The Prior art panel on a feature's page (prior-art entry FF-2). The server sends GET /api/features/<slug>/prior-art
  // (server/core/prior_art_panel.py). Every use/adapt result gets Adopt / Build buttons and an optional reason; the answer is
  // recorded as a labelled case by POST /api/features/<slug>/prior-art/answer. No dialogs: the reason is an inline input.
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const STATE_CLASS = { 'no-search': 'muted', error: 'red', failed: 'red', 'nothing-found': 'muted', done: '' };
  function link(r) {
    const u = r.url || '';
    return /^https?:\/\//.test(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(r.name)}</a>` : `<b>${esc(r.name)}</b>${u ? ` <small>${esc(u)}</small>` : ''}`;
  }
  function meta(r) {
    const bits = [];
    if (r.license) bits.push('license ' + r.license);
    if (r.stars != null) bits.push(r.stars + ' stars');
    if (r.last_commit) bits.push('last commit ' + r.last_commit);
    return bits.length ? `<small> · ${esc(bits.join(' · '))}</small>` : '';
  }
  function answerHtml(r) {
    const a = r.answer;
    if (a) return `<span class="tag" data-answered="${esc(a.answer)}">answered: ${esc(a.answer)}${a.ownerReason ? ' · ' + esc(a.ownerReason) : ''}</span>`;
    return `<span class="pa-answer" data-pa-key="${esc(r.key)}"><input class="pa-reason" placeholder="reason (optional)" aria-label="reason">`
      + `<button data-pa-answer="adopt">Adopt</button><button data-pa-answer="build">Build</button></span>`;
  }
  // One line for the top of the checklist page, or '' when there is nothing to say.
  function summaryHtml(p) {
    if (!p || p.state === 'no-search') return '';
    return `<div class="pa-summary ${STATE_CLASS[p.state] || ''}" data-pa-open="1">Prior art: ${esc(p.message)} <small>(open the panel)</small></div>`;
  }
  function panelHtml(p) {
    if (!p) return '<p><small>No prior-art data.</small></p>';
    const parts = [`<h2>Prior art</h2><p class="pa-state ${STATE_CLASS[p.state] || ''}" data-pa-state="${esc(p.state)}">${esc(p.message)}</p>`];
    if (p.searched) parts.push(`<p><small>searched ${esc(p.searched)} · ${p.queries} queries · ${p.total} results (use ${p.counts.use}, adapt ${p.counts.adapt}, learn ${p.counts.learn}, ignore ${p.counts.ignore})</small></p>`);
    if (p.error) parts.push(`<pre>${esc(p.error)}</pre>`);
    if (p.failures && p.failures.length) parts.push(`<p><small>failed or skipped steps:</small></p><ul>${p.failures.map(f => `<li><small>${esc(f)}</small></li>`).join('')}</ul>`);
    if (p.adopt && p.adopt.length) {
      parts.push('<h3>Adopt or build?</h3>');
      parts.push(p.adopt.map(r => `<div class="row pa-row" data-pa-row="${esc(r.key)}"><span class="tag">${esc(r.label)}</span><span class="ti">${link(r)}${meta(r)}<br><small>${esc(r.reason || '')}</small></span><span class="acts">${answerHtml(r)}</span></div>`).join(''));
    }
    if (p.othersTotal) {
      parts.push(`<details><summary>Learn from / ignore: ${p.othersTotal}${p.othersTotal > p.others.length ? ` (first ${p.others.length} shown)` : ''}</summary>`
        + p.others.map(r => `<div class="row"><span class="tag">${esc(r.label)}</span><span class="ti">${link(r)}${meta(r)}${r.reason ? `<br><small>${esc(r.reason)}</small>` : ''}</span></div>`).join('')
        + '</details>');
    }
    return parts.join('');
  }
  const api = { panelHtml, summaryHtml, answerHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.priorArtView = api;
})(typeof window !== 'undefined' ? window : globalThis);
