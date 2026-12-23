// Feature Forge's host adapter for the work-queue list (web/vendor/work-queue/README of the module: fetchPage, fetchCounts, reorderFeatures,
// rowActions, openRow). The list shows features only. The page keeps the library (features, saved order, last rank push); the adapter reads it
// from the page and fetches it from /api/features and /api/features/order only when the page has none yet.
//
// host: { get() -> {features, order, rankSync, sorting}, set(patch), loaded() -> bool, filtered() -> the features the chosen filter pill shows,
//         api(url), post(url, body), toast(text), changed() after a saved order, openFeature(slug), openStall(slug) }
(function () {
  'use strict';

  var inNode = typeof module !== 'undefined' && !!module.exports;
  var featureOrder = inNode ? require('./feature-order.js') : globalThis.featureOrder;
  var featureCounts = inNode ? require('./feature-counts.js').featureCounts : globalThis.featureCounts;
  var stallView = inNode ? require('./stall-view.js') : globalThis.stallView;
  // Unset when the module did not load: the page then never calls the adapter, so this file must still load quietly.
  var paging = inNode ? require('./vendor/work-queue/index.js').paging : (globalThis.WorkQueue || {}).paging;

  var STATUSES = ['Grilling', 'Planned', 'Filed', 'Building', 'Done'];
  // Sort mode's divider between the ranked features and the rest. It travels through the list as a row so that a drag can land on it.
  var LINE = 'sort-line';

  function displayRow(f, rank) {
    return { id: f.slug, kind: 'feature', parent: null, number: rank ? '#' + rank : '', depth: 0, severity: null, chip: f.status,
             reason: '', name: f.title, collapsed: false, hasChildren: false, feature: f };
  }

  function lineRow(anyPlaced) {
    return { id: LINE, kind: 'feature', parent: null, number: '', depth: 0, severity: null, chip: null, reason: '',
             name: (anyPlaced ? '' : 'No feature is ranked yet. ') + 'Drag a feature above this line to rank it · below it to unrank',
             collapsed: false, hasChildren: false };
  }

  // The saved ranking after a drag. In Sort mode `ids` holds every feature and the line: what sits above the line is ranked, what sits below is
  // not. A ranked slug that was not on screen keeps its place.
  function nextOrder(current, ids) {
    var cut = ids.indexOf(LINE);
    if (cut < 0) return paging.mergeFeatureOrder(current, ids);
    var next = ids.slice(0, cut);
    current.forEach(function (slug, i) {
      if (ids.indexOf(slug) < 0) next.splice(Math.min(i, next.length), 0, slug);
    });
    return next;
  }

  function createAdapter(host) {
    function library() {
      if (host.loaded()) return Promise.resolve(host.get());
      return Promise.all([host.api('/api/features'), host.api('/api/features/order')]).then(function (replies) {
        host.set({ features: replies[0], order: replies[1].order || [], rankSync: replies[1].rankSync || null });
        return host.get();
      });
    }

    // Every row of the view on screen, in the order it is shown.
    function rowsOf(state) {
      var ranks = featureOrder.rankMap(state.features, state.order);
      var row = function (f) { return displayRow(f, ranks[f.slug] || 0); };
      if (state.sorting) {
        var split = featureOrder.splitPlaced(state.features, state.order);
        return split.placed.map(row).concat([lineRow(split.placed.length > 0)], split.unplaced.map(row));
      }
      var shown = host.filtered();
      // The Done view reads newest completion first; every other view keeps the saved order.
      if (shown.length && shown.every(function (f) { return f.status === 'Done'; })) shown = featureOrder.sortDone(shown);
      return shown.map(row);
    }

    function countsOf(rows, features) {
      var counts = paging.countsOf(rows);
      var pills = featureCounts(features, STATUSES);
      Object.assign(pills, stallView.counts(features));
      counts.pills = pills;
      return counts;
    }

    // filter: the list's colour filter, null for every row. Feature Forge's own filter pills are applied by host.filtered().
    function fetchPage(filter, offset, limit) {
      return library().then(function (state) {
        var rows = rowsOf(state);
        var passing = filter ? rows.filter(function (r) { return r.severity === filter; }) : rows;
        return { rows: passing.slice(offset, offset + limit), counts: countsOf(rows, state.features),
                 features: state.features, rankSync: state.rankSync };
      });
    }

    function fetchCounts(features) {
      return library().then(function (state) { return countsOf(rowsOf(state), features || state.features); });
    }

    function reorderFeatures(ids) {
      var current = host.get().order;
      var next = nextOrder(current, ids);
      var same = next.length === current.length && next.every(function (s, i) { return s === current[i]; });
      if (same) { host.changed(); return Promise.resolve(); }
      return host.post('/api/features/order', { order: next }).then(function (r) {
        host.set({ order: r.order, rankSync: r.rankSync, features: r.features });
        host.changed();
      }, function (e) {
        host.toast('Order not saved: ' + e.message);
        throw e;
      });
    }

    // The card's one button today is its stall line: it opens the feature at the stuck piece.
    function rowActions(row) {
      var text = row.feature ? stallView.lineText(row.feature) : '';
      return text ? [{ label: text, run: function () { return host.openStall(row.id); } }] : [];
    }

    function openRow(row) {
      var slug = typeof row === 'string' ? row : row.id;
      if (slug === LINE) return undefined;
      return host.openFeature(slug);
    }

    return { fetchPage: fetchPage, fetchCounts: fetchCounts, reorderFeatures: reorderFeatures, rowActions: rowActions, openRow: openRow };
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }

  // One feature as a sidebar row. The vendored ListView cannot draw this row: its rowHtml has no slot for the pin button, the done count and bar,
  // the repo name or the stall line, and it draws its own second Sort button. So the adapter draws the page's card markup, and the page's own
  // pin ([data-pin]), open (.card[data-s]), stall ([data-stall]) and drag (.card[data-drag], #sortLine) handlers act on it unchanged.
  // opts: { rank: the #n shown, drag: Sort mode, placed: above the Sort line, pinned: bool, current: the open feature }
  function cardHtml(f, opts) {
    var o = opts || {};
    var pct = f.total ? Math.round(100 * f.ticked / f.total) : 0;
    var rank = o.rank || 0;
    var done = featureOrder.completedLabel(f);
    return '<div class="card' + (o.current ? ' on' : '') + '" data-s="' + esc(f.slug) + '"' +
      (o.drag ? ' draggable="true" data-drag="' + (o.placed ? 'placed' : 'unplaced') + '"' : '') + '><div class="t"><span>' +
      (o.drag ? '<span class="grip" title="Drag to rank">\u283f</span>' : '') +
      (rank ? '<span class="rk" data-rank="' + rank + '">#' + rank + '</span>' : '') + esc(f.title) +
      '<button class="pinBtn' + (o.pinned ? ' on' : '') + '" data-pin="' + esc(f.slug) + '" title="' + (o.pinned ? 'Unpin' : 'Pin') +
      ' this feature">' + (o.pinned ? '\ud83d\udccc' : '\ud83d\udccd') + '</button></span>' +
      '<span class="chip ' + esc(f.status) + '">' + esc(f.status) + '</span></div>' +
      '<small>' + f.ticked + '/' + f.total + ' done' + (f.repo ? ' \u00b7 ' + esc(f.repo) : '') + (done ? ' \u00b7 ' + esc(done) : '') + '</small>' +
      '<div class="' + stallView.barClass(f) + '"><i style="width:' + pct + '%"></i></div>' + stallView.lineHtml(f) + '</div>';
  }

  // The rows of fetchPage as the sidebar list. opts: { sorting, current: open slug, pinned(slug) -> bool }.
  function listHtml(rows, opts) {
    var o = opts || {};
    if (!rows || !rows.length) return '<div class="card"><small>No features in this view.</small></div>';
    var placed = !!o.sorting && rows.some(function (r) { return r.id === LINE; });
    return rows.map(function (row) {
      if (row.id === LINE) {
        placed = false;
        return '<div class="sortline" id="sortLine" data-drop="end">' + esc(row.name) + '</div>';
      }
      return cardHtml(row.feature, { rank: parseInt(String(row.number || '').slice(1), 10) || 0, drag: !!o.sorting, placed: placed,
                                     pinned: typeof o.pinned === 'function' ? !!o.pinned(row.id) : false, current: o.current === row.id });
    }).join('');
  }

  var api = { createAdapter: createAdapter, nextOrder: nextOrder, LINE: LINE, cardHtml: cardHtml, listHtml: listHtml };
  if (inNode) module.exports = api;
  else globalThis.featureAdapter = api;
})();
