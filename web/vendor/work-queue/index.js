// The one place Feature Forge reads the vendored work-queue module from. This file is Feature Forge's own: scripts/vendor.js does not write it
// (see ../README.md). Load it after the four module scripts. It throws when a part of the module did not load, and then window.WorkQueue stays
// unset, which the page answers with its legacy list.
(function () {
  'use strict';
  var parts = {
    rows: ['WorkQueueRows', './row-model.js'],
    renderer: ['WorkQueueRenderer', './list-renderer.js'],
    paging: ['WorkQueueListPaging', './list-paging.js'],
    view: ['ListView', './list-view.js']
  };
  var inNode = typeof module !== 'undefined' && !!module.exports;
  var found = {};
  var missing = [];
  Object.keys(parts).forEach(function (key) {
    var part = inNode ? require(parts[key][1]) : globalThis[parts[key][0]];
    if (part) found[key] = part;
    else missing.push(parts[key][1].slice(2));
  });
  if (missing.length) throw new Error('work-queue module not loaded: ' + missing.join(', '));
  if (inNode) module.exports = found;
  else globalThis.WorkQueue = found;
})();
