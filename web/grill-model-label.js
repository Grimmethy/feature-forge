(function (root) {
  // Pure render helper for the Grill panel model badge. No DOM, no timers, no network.
  // info: { lane|provider, model, forced, reason, refused, reasons: {local, cloud} | [..], localReason, cloudReason }
  // Returns { label, lane, reason, reasons } and never throws.
  function str(v) { return typeof v === 'string' ? v.trim() : ''; }
  function renderModelLabel(info) {
    const i = info && typeof info === 'object' ? info : {};
    const raw = str(i.lane || i.provider).toLowerCase();
    const lane = raw === 'cloud' || raw === 'claude' || raw === 'cloud lane' ? 'cloud' : raw === 'local' || raw === 'ollama' ? 'local' : '';
    let label;
    if (lane === 'local') label = 'local ' + (str(i.model) || 'model');
    else if (lane === 'cloud') label = 'cloud lane';
    else label = 'model unknown';
    let reasons = [];
    const r = i.reasons;
    if (Array.isArray(r)) reasons = r.map(str).filter(Boolean);
    else if (r && typeof r === 'object') reasons = [str(r.local), str(r.cloud)].filter(Boolean);
    else reasons = [str(i.localReason), str(i.cloudReason)].filter(Boolean);
    const refused = !!i.refused || (!lane && reasons.length > 0);
    if (refused) label = 'no model available';
    const reason = refused ? '' : (i.forced || str(i.reason) ? str(i.reason) : '');
    return { label: label, lane: lane, reason: reason, reasons: refused ? reasons : [] };
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = { renderModelLabel };
  else root.renderModelLabel = renderModelLabel;
})(typeof window !== 'undefined' ? window : globalThis);
