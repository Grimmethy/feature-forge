(function (root) {
  // Milestone filter of the checklist page: one row of buttons above the items, narrowing the list to one milestone number,
  // to the held items, or to the items without a milestone. The buttons are plain taps (no hover), they wrap at 375 px, and
  // no number is capped: the buttons are built from the milestones the items actually carry. An item's milestone is the
  // {n, state} the checklist route lists (the 'milestone' field, or the old 'Milestone <n>:' body line); null when it has none.
  const num = i => (i && i.milestone && Number.isFinite(Number(i.milestone.n))) ? Number(i.milestone.n) : null;
  // The buttons for these items: [{key, label, count}] in the order All, Milestone <n> ascending, Held, No milestone; [] when no item has a milestone.
  function options(items) {
    const list = items || [];
    if (!list.some(i => num(i) !== null)) return [];
    const out = [{ key: 'all', label: 'All', count: list.length }];
    [...new Set(list.map(num).filter(n => n !== null))].sort((a, b) => a - b)
      .forEach(n => out.push({ key: String(n), label: 'Milestone ' + n, count: list.filter(i => num(i) === n).length }));
    const held = list.filter(i => i.held).length;
    if (held) out.push({ key: 'held', label: 'Held', count: held });
    const none = list.filter(i => num(i) === null).length;
    if (none) out.push({ key: 'none', label: 'No milestone', count: none });
    return out;
  }
  function matches(item, key) {
    if (!key || key === 'all') return true;
    if (key === 'none') return num(item) === null;
    if (key === 'held') return !!item.held;
    return num(item) === Number(key);
  }
  function filter(items, key) { return (items || []).filter(i => matches(i, key)); }
  // The bar as html. A key no button has any more (the milestone was cleared) is shown as All by the caller; here it just marks nothing.
  function barHtml(items, key, esc) {
    const opts = options(items);
    if (!opts.length) return '';
    const e = esc || (s => String(s));
    return '<div class="msbar" role="group" aria-label="Filter by milestone">' + opts.map(o =>
      `<button type="button" data-msfilter="${e(o.key)}" aria-pressed="${(key || 'all') === o.key}">${e(o.label)} (${o.count})</button>`).join('') + '</div>';
  }
  const api = { options, matches, filter, barHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.milestoneFilter = api;
})(typeof window !== 'undefined' ? window : globalThis);
