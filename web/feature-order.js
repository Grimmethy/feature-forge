(function (root) {
  // The owner's feature order in the sidebar (Sort mode). `order` is the saved list of PLACED slugs, top priority first; a feature it does not name is
  // "not ranked". Pure helpers: the page calls them on a drop and sends the result to POST /api/features/order.

  // -> { placed: [feature...] in saved order, unplaced: [feature...] in the given order }. Slugs in `order` that are no feature are ignored.
  function splitPlaced(features, order) {
    const bySlug = new Map((features || []).map(f => [f.slug, f]));
    const seen = new Set();
    const placed = [];
    (order || []).forEach(s => { if (bySlug.has(s) && !seen.has(s)) { seen.add(s); placed.push(bySlug.get(s)); } });
    return { placed, unplaced: (features || []).filter(f => !seen.has(f.slug)) };
  }

  // The rank number each feature shows: { slug: n } for the PLACED features that are not Done, numbered from 1 down the saved order, so the top
  // non-Done feature is #1 and a Done feature (even one still named in `order`) has no entry and shows no number.
  function rankMap(features, order) {
    const out = {};
    let n = 0;
    splitPlaced(features, order).placed.forEach(f => { if (f.status !== 'Done') out[f.slug] = ++n; });
    return out;
  }

  // The new saved order after `slug` is dropped. target = { before: slug } (insert above that placed row), { end: true } (the bottom of the ranked part)
  // or { unrank: true } (take it out of the order). Returns null when nothing changes or the drop makes no sense.
  function orderAfterDrop(order, slug, target) {
    const cur = (order || []).slice();
    if (!slug || !target) return null;
    const without = cur.filter(s => s !== slug);
    let next;
    if (target.unrank) next = without;
    else if (target.end) next = without.concat([slug]);
    else if (target.before && target.before !== slug && without.includes(target.before)) { next = without.slice(); next.splice(next.indexOf(target.before), 0, slug); }
    else return null;
    return next.length === cur.length && next.every((s, i) => s === cur[i]) ? null : next;
  }

  // The badge text: '' when there is nothing to tell. An order that was never pushed, or whose last push failed, is "not synced".
  function syncNote(order, rankSync) {
    if (!(order || []).length) return '';
    if (rankSync && rankSync.synced) return '';
    return 'Rank not synced' + (rankSync && rankSync.error ? ': ' + rankSync.error : '');
  }

  // The Done features, newest completion first (`completed` is an epoch in seconds, sent by the server). Ties and a missing time keep the given order.
  function sortDone(features) {
    const done = (features || []).filter(f => f.status === 'Done').map((f, i) => ({ f, i }));
    done.sort((a, b) => ((Number(b.f.completed) || 0) - (Number(a.f.completed) || 0)) || a.i - b.i);
    return done.map(x => x.f);
  }

  // 'Completed 2026-12-13' for a Done feature (UTC date), '' for any other or one with no time. Plain text that wraps in a narrow column.
  function completedLabel(f) {
    if (!f || f.status !== 'Done' || !(Number(f.completed) > 0)) return '';
    return 'Completed ' + new Date(Number(f.completed) * 1000).toISOString().slice(0, 10);
  }

  const api = { splitPlaced, rankMap, orderAfterDrop, syncNote, sortDone, completedLabel };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.featureOrder = api;
})(typeof window !== 'undefined' ? window : globalThis);
