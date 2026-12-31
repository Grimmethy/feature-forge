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
    // Adapter-owned state that is not part of the page library. Only openRow writes to it.
    var adapterState = {};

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
      if (typeof host.openFeature !== 'function') throw new Error('Feature has no entry host');
      adapterState.openingSince = Date.now();
      return host.openFeature(slug);
    }

    return { fetchPage: fetchPage, fetchCounts: fetchCounts, reorderFeatures: reorderFeatures, rowActions: rowActions, openRow: openRow };
  }

  var api = { createAdapter: createAdapter, nextOrder: nextOrder, LINE: LINE };
  if (inNode) module.exports = api;
  else globalThis.featureAdapter = api;
})();
