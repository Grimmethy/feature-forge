# feature-forge: web/

<!-- wiki-index:start -->
Back to the [[doc/index/feature-forge|repo map]].

## feature

- `web/feature-counts.js` -- Counts features by status into buckets for UI pill display.
- `web/feature-order.js` -- Pure helpers for sidebar feature ordering, ranking, and sync state.

## grill

- `web/grill-model-label.js` -- Renders a model label string for the Grill panel UI from model info.
- `web/grill-working-state.js` -- Renders a grill working state UI with a CSS-only timer and a one-shot backstop timeout.

## other

- `web/checkoff-view.js` -- Generates HTML and text for check-off features in a task management interface.
- `web/critical-client.js` -- Provides a browser and Node client for dashboard critical-state API endpoints.
- `web/index.html` -- An HTML file defining a dark-themed UI with CSS variables, layout styles, and component classes for a feature management application.
- `web/lost-work.js` -- Generates UI tags and buttons for tasks whose work was lost during sync.
- `web/milestone-filter.js` -- Filters a checklist by milestone number, held status, or no milestone.
- `web/prior-art-view.js` -- Renders the prior art panel and proposals list for feature adoption decisions.
- `web/rank-changes.js` -- A browser script exposing rank-changes helpers: esc, fetchRankChanges, undoRankChange, rankChangesChipHtml, rankChangesListHtml.
- `web/stall-view.js` -- Utility for rendering stall status colors, filters, and text on a feature board.
- `web/title-filter.js` -- Filters sidebar feature lists by case-insensitive substring matching on title, slug, or repo.
- `web/work-queue-adapter.js` -- A JavaScript module defining a work-queue adapter with functions for fetching, displaying, and reordering features.
<!-- wiki-index:end -->
