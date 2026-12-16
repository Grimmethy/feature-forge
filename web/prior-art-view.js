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
    if (a) {
      let extra = '';
      if (a.starredAt) extra += ` <span class="tag starred" data-starred="1" title="starred ${esc(a.starredAt)}">★ starred</span>`;
      if (a.starError) extra += ` <span class="tag warn" data-star-error="1" title="${esc(a.starError)}">star failed</span>`;
      return `<span class="tag" data-answered="${esc(a.answer)}">answered: ${esc(a.answer)}${a.ownerReason ? ' · ' + esc(a.ownerReason) : ''}${extra}</span>`;
    }
    // data-pa-slug: set on the Proposals page, where no feature is open; the feature page leaves it out and uses the open feature
    return `<span class="pa-answer" data-pa-key="${esc(r.key)}"${r.slug ? ` data-pa-slug="${esc(r.slug)}"` : ''}><input class="pa-reason" placeholder="reason (optional)" aria-label="reason">`
      + `<button data-pa-answer="adopt">Adopt</button><button data-pa-answer="build">Build</button></span>`;
  }
  // One line for the top of the checklist page, or '' when there is nothing to say.
  function summaryHtml(p) {
    if (!p || p.state === 'no-search') return '';
    return `<div class="pa-summary ${STATE_CLASS[p.state] || ''}" data-pa-open="1">Prior art: ${esc(p.message)} <small>(open the panel)</small></div>`;
  }
  // The state of the search run of the open feature, under the "Search now" button (server/core/feature_search_runner.py).
  function runHtml(run) {
    if (!run || !run.message) return '';
    return `<span class="${run.state === 'failed' || run.state === 'refused' ? 'warn' : ''}" data-pa-run="${esc(run.state)}">${esc(run.message)}</span>`;
  }
  // The line under the list filters while "Search all filtered" runs, '' when there was no such run.
  function batchHtml(b) {
    if (!b || !b.total) return '';
    const failed = b.failed && b.failed.length ? `<span class="warn"> · ${b.failed.length} failed: ${esc(b.failed.map(f => f.slug).join(', '))}</span>` : '';
    const now = b.running ? ` · running: ${esc(b.running)}` : '';
    return `<small data-pa-batch="${b.running || b.queued ? 'running' : 'done'}">Searched ${b.finished} of ${b.total}${now}${failed}</small>`;
  }
  function panelHtml(p) {
    if (!p) return '<p><small>No prior-art data.</small></p>';
    const parts = [`<h2>Prior art</h2><p class="pa-state ${STATE_CLASS[p.state] || ''}" data-pa-state="${esc(p.state)}">${esc(p.message)}</p>`];
    parts.push(`<p class="pa-search"><button class="primary" data-pa-search="1">Search now</button> <span id="paRun" role="status">${runHtml(p.run)}</span></p>`);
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
  // The Proposals page's main list (design D12): every use/adapt result across features, unanswered first.
  function proposalsHtml(rows) {
    if (!rows || !rows.length) return '<div class="pa-props" data-pa-props="0"><h3>Adopt or build</h3><p><small>No use or adapt result from any prior-art search yet.</small></p></div>';
    const open = rows.filter(r => !r.answer).length;
    return `<div class="pa-props" data-pa-props="${rows.length}"><h3>Adopt or build <small>${open} waiting on your answer, ${rows.length - open} answered</small></h3>`
      + rows.map(r => `<div class="row pa-row" data-pa-row="${esc(r.key)}" data-pa-feature="${esc(r.slug)}"><span class="tag">${esc(r.label)}</span>`
        + `<span class="ti">${link(r)}${meta(r)}<br><small>${esc(r.reason || '')}</small><br><small>feature: <a href="#" class="pa-feature" data-s="${esc(r.slug)}">${esc(r.title || r.slug)}</a> · ${esc(r.question || '')}${r.waiting && !r.answer ? ' · <b>waiting on your answer</b>' : ''}</small></span>`
        + `<span class="acts">${answerHtml(r)}</span></div>`).join('') + '</div>';
  }
  const api = { panelHtml, summaryHtml, answerHtml, proposalsHtml, runHtml, batchHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.priorArtView = api;
})(typeof window !== 'undefined' ? window : globalThis);
