(function (root) {
  // Sidebar title filter (task "sidebar search does not filter the feature list"): typing in the search box narrows the list by a
  // case-insensitive substring of the feature's title, slug or repo. An empty box shows everything. The content search (Enter) is separate.
  const norm = s => String(s == null ? '' : s).toLowerCase();
  function matches(f, q) {
    const needle = norm(q).trim();
    if (!needle) return true;
    return [f && f.title, f && f.slug, f && f.repo].some(v => norm(v).includes(needle));
  }
  function filter(features, q) { return (features || []).filter(f => matches(f, q)); }
  const api = { matches, filter };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.titleFilter = api;
})(typeof window !== 'undefined' ? window : globalThis);
