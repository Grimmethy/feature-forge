/**
 * Rank-changes client for the dashboard.
 *
 * fetchRankChanges()    -> GET  /api/rank-changes
 * undoRankChange(row)   -> POST /api/rank-changes/undo  with {entry_id, old_rank, old_index}
 * rankChangesChipHtml   -> a chip button or a plain text
 * rankChangesListHtml   -> one column, one row per change
 *
 * Every function is triggered by its caller; nothing here polls or uses a timer.
 * Network errors (fetch rejects) are not caught and propagate to the caller.
 *
 * Loads as a plain browser <script> (exposed as window.RankChanges) and as a CommonJS module under node --test.
 * Wrapped in a function so its names are not globals: index.html declares its own esc.
 */
(function () {
  'use strict';

  /**
   * HTML-escape a string: < > & " '
   * @param {string} s
   * @returns {string}
   */
  function esc(s) {
    if (s == null) return '';
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  /**
   * Send one JSON request and normalise the response.
   * @param {string} root - Base URL without a trailing slash.
   * @param {string} method - HTTP method.
   * @param {string} path - Path beginning with /api.
   * @param {object} [payload] - JSON body, if any.
   * @returns {Promise<{ok: boolean, status: number, body: any}>}
   */
  async function request(root, method, path, payload) {
    const init = { method, headers: {} };
    if (payload !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(payload);
    }
    const response = await fetch(`${root}${path}`, init);
    const text = await response.text();
    let body = null;
    if (text !== '') {
      try {
        body = JSON.parse(text);
      } catch (_err) {
        body = text;
      }
    }
    return { ok: response.ok, status: response.status, body };
  }

  /**
   * Fetch today's rank changes from the dashboard.
   * @returns {Promise<Array>} Parsed JSON array of change objects.
   */
  async function fetchRankChanges() {
    const res = await request('', 'GET', '/api/rank-changes');
    if (!res.ok) {
      const msg = res.body && typeof res.body === 'object' && res.body.error
        ? res.body.error
        : `rank changes: ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return res.body || [];
  }

  /**
   * Undo one rank change.
   * @param {{entry_id: string, old_rank: number, old_index: number}} row
   * @returns {Promise<{ok: boolean, status: number, body: any}>}
   */
  async function undoRankChange(row) {
    return request('', 'POST', '/api/rank-changes/undo', {
      entry_id: row.entry_id,
      old_rank: row.old_rank,
      old_index: row.old_index,
    });
  }

  /**
   * Render the rank-changes chip: a button when there are changes, plain text when there are none.
   * @param {Array} rows
   * @returns {string}
   */
  function rankChangesChipHtml(rows) {
    if (!rows || rows.length === 0) {
      return '<span>no rank changes today</span>';
    }
    const n = rows.length;
    return `<button type="button" data-feature="rank-changes">${n} rank changes today</button>`;
  }

  /**
   * Render one column of rank-change rows.
   * @param {Array} rows  - each row: {entry_id, old_rank, new_rank, old_index, reason, event, at}
   * @param {object} titles - {reasonTitle, eventTitle, atTitle, undoLabel}
   * @returns {string}
   */
  function rankChangesListHtml(rows, titles) {
    const t = titles || {};
    const colCls = 'rc-col';
    const rowCls = 'rc-row';
    const sepCls = 'rc-sep';
    const btnCls = 'rc-undo';

    const out = [];
    out.push(`<div class="${colCls}">`);
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      if (i > 0) out.push(`<div class="${sepCls}"></div>`);
      out.push(`<div class="${rowCls}">`);
      out.push(`<div class="rc-field rc-title">${esc(r.entry_id)}</div>`);
      out.push(`<div class="rc-field rc-rank">${esc(r.old_rank)} &rarr; ${esc(r.new_rank)}</div>`);
      out.push(`<div class="rc-field rc-reason">${esc(t.reasonTitle || 'reason')}: ${esc(r.reason)}</div>`);
      out.push(`<div class="rc-field rc-event">${esc(t.eventTitle || 'event')}: ${esc(r.event)}</div>`);
      out.push(`<div class="rc-field rc-at">${esc(t.atTitle || 'at')}: ${esc(r.at)}</div>`);
      out.push(`<div class="rc-field rc-undo-wrap"><button type="button" class="${btnCls}" data-entry="${esc(r.entry_id)}">${esc(t.undoLabel || 'Undo')}</button></div>`);
      out.push(`</div>`);
    }
    out.push(`</div>`);
    return out.join('\n');
  }

  const RC = { esc, fetchRankChanges, undoRankChange, rankChangesChipHtml, rankChangesListHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = RC;
  if (typeof window !== 'undefined') window.RankChanges = RC;
})();
