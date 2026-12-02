(function (root) {
  // Text for the check-off features of the page: how a ticked item says WHO or WHAT ticked it, and the result of the sweep. Pure: strings in, strings out.
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  // -> { kind, text, title, undo } for an item's tags, or null for an ordinary merge or an open item.
  //   'hand'     ticked with Mark done (manual + marked): 'marked done by hand: <reason>', and it can be undone
  //   'hand-old' an older hand tick without the marked tag: 'ticked by hand', no undo here
  //   'other'    done by another task (done-by, not a hand tick): 'done by another task', the ids in the title
  function doneNote(meta) {
    const m = meta || {};
    if (m.manual === 'true' && m.marked) {
      return { kind: 'hand', text: 'marked done by hand: ' + (m.superseded || 'no reason recorded'), title: (m['done-by'] ? 'done by ' + m['done-by'] + ', ' : '') + 'marked ' + m.marked, undo: true };
    }
    if (m.manual === 'true') return { kind: 'hand-old', text: 'ticked by hand', title: m.superseded || '', undo: false };
    if (m['done-by']) return { kind: 'other', text: 'done by another task', title: String(m['done-by']).split(',').join(', '), undo: false };
    return null;
  }

  // The sweep's answer as HTML: what was (or would be) ticked, what was left undecided and why, and a button to tick the clear cases after a dry run.
  function sweepHtml(result) {
    const r = result || {};
    if (r.error) return `<h2>Check-off sweep</h2><p class="warn">The sweep could not run: ${esc(r.error)}</p>`;
    const ticked = r.ticked || [], undecided = r.undecided || [];
    const rows = list => list.map(x => `<div class="row"><span class="id">${esc(x.item)}</span><span class="ti">${esc(x.slug)}<br><small>${esc(x.why)}</small></span></div>`).join('');
    const head = r.dryRun
      ? `<p>Dry run: nothing was changed. ${ticked.length ? `<button id="bSweepTick" class="primary">Tick the ${ticked.length} clear case${ticked.length === 1 ? '' : 's'}</button>` : 'There is nothing clear to tick.'}</p>`
      : `<p>Done: ${ticked.length} item${ticked.length === 1 ? '' : 's'} ticked.</p>`;
    return `<h2>Check-off sweep</h2><p><small>${esc(r.features || 0)} features read.</small></p>${head}`
      + `<h3 id="sweepTicked" data-count="${ticked.length}">${r.dryRun ? 'Would tick' : 'Ticked'} (${ticked.length})</h3>${rows(ticked) || '<p><small>None.</small></p>'}`
      + `<h3 id="sweepUndecided" data-count="${undecided.length}">Not decided, left open (${undecided.length})</h3>${rows(undecided) || '<p><small>None.</small></p>'}`;
  }

  const api = { doneNote, sweepHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.checkoffView = api;
})(typeof window !== 'undefined' ? window : globalThis);
