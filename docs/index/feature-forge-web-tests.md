# feature-forge: web/tests/

<!-- wiki-index:start -->
Back to the [[doc/index/feature-forge|repo map]].

## add

- `web/tests/add-item-back-to-back.test.js` -- Tests that two back-to-back item adds each send their own title and body, the Title input never holds the other item's body, and padded titles are trimmed.
- `web/tests/add-item-focus.test.js` -- It tests wireChecklistAdd behavior using extracted HTML source run in a Node VM with fakes.

## checklist

- `web/tests/checklist-card-width.test.js` -- Verifies CSS rules for responsive layout of a checklist card in an HTML file.
- `web/tests/checklist-draw-error.test.js` -- A Node test that exercises the openFile block from web/index.html inside a vm context to verify error handling when drawing the checklist fails.

## file

- `web/tests/file-chain-button.test.js` -- Tests the file-first refusal button that chains dependency filing.
- `web/tests/file-confirm.test.js` -- Tests the file confirmation dialog behavior and HTML generation in the web application.

## grill

- `web/tests/grill-busy-send.test.js` -- Tests the Ctrl+Enter keydown handler in the Grill answer box.
- `web/tests/grill-error-text.test.js` -- Validates the Grill panel error text formatting and gstream integration.
- `web/tests/grill-markers.test.js` -- Verifies the gStripMarkers function strips markers from grill panel replies.
- `web/tests/grill-save.test.js` -- Tests the Grill panel save handler by extracting it from index.html and running it in a sandbox.
- `web/tests/grill-send-failure.test.js` -- Tests that a failed Grill send leaves no user bubble and keeps text in the box, while a successful send shows one bubble and clears the box.
- `web/tests/grill-state.test.js` -- Node test suite verifying HTML attributes and JavaScript functions for a grill panel interface.

## rank

- `web/tests/rank-changes-wired.test.js` -- Three node tests asserting index.html loads rank-changes.js before an inline script and places a chip container above #filters.
- `web/tests/rank-changes.test.js` -- Tests esc, fetchRankChanges, undoRankChange, rankChangesChipHtml, and rankChangesListHtml with a fake fetch.

## repo

- `web/tests/repo-button-busy.test.js` -- Tests the repo button behavior during repo chooser loading and error states.
- `web/tests/repo-created-heading.test.js` -- Tests the rcDone function and its invocation order in the create repo flow.

## work

- `web/tests/work-queue-adapter.test.js` -- Tests the work-queue adapter's five functions for fetching, sorting, and reordering features.
- `web/tests/work-queue-list-paging.test.js` -- Tests five helper functions from a vendored list-paging module with direct assertions on their outputs.
- `web/tests/work-queue-vendor.test.js` -- Tests a vendored work-queue module's completeness, index.js exports, and missing-script error behavior.

## other

- `web/tests/create-busy.test.js` -- Tests the new feature form create button disabling and duplicate prevention.
- `web/tests/critical-controls.test.js` -- Tests critical client API calls and verifies index.html wiring, badge logic, error handling, and runtime behavior.
- `web/tests/edit-pane-opens-at-top.test.js` -- Tests for a function that opens an editor at the top of a long file.
- `web/tests/feature-card-tap.test.js` -- Tests that openRow reports a missing entry host and rethrows a failed openFeature error to its caller in the work-queue adapter.
- `web/tests/milestone-filter.test.js` -- Tests the milestone filter module and verifies its HTML output and integration with the page.
- `web/tests/new-feature-form.test.js` -- Tests verify similar-features list behavior, timer debouncing, and duplicate feature handling in index.html.
- `web/tests/pin-form.test.js` -- Tests verify pin form behavior including validation, API responses, and click handling.
<!-- wiki-index:end -->
