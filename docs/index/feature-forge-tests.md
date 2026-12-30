# feature-forge: tests/

<!-- wiki-index:start -->
Back to the [[doc/index/feature-forge|repo map]].

## browser

- `tests/browser_checklist_panel.mjs` -- End-to-end Playwright test of the checklist panel UI and its fake chat plugin integration.
- `tests/browser_create_repo.mjs` -- End-to-end Playwright test verifying the Create repo button workflow.
- `tests/browser_filing_panel.mjs` -- End-to-end Playwright test of the filing panel UI behavior.
- `tests/browser_filing_server.py` -- A throwaway server for tests that fakes filing and repo operations.
- `tests/browser_grill_panel.mjs` -- Real-browser test of the repo chooser and grill panel against a fake chat plugin.
- `tests/browser_grill_reopen.mjs` -- End-to-end test verifying the Grill panel session reopen behavior at 375px viewport width.
- `tests/browser_milestone_filter.mjs` -- Playwright test verifying the milestone filter UI on mobile and desktop viewports.
- `tests/browser_phone_layout.mjs` -- A Playwright test verifying phone and desktop layouts with mocked API responses and viewport assertions.
- `tests/browser_pieces_panel.mjs` -- Real-browser test verifying the sub-pieces panel rendering under checklist rows.
- `tests/browser_proposals_panel.mjs` -- Real-browser test of the Proposals panel's ranking, dismissal, and outward request flows.
- `tests/browser_proposals_server.py` -- A throwaway server for testing the browser proposals panel.
- `tests/browser_search_now.mjs` -- End-to-end Playwright test of the prior-art search feature with a fake server.
- `tests/browser_sidebar_filter.mjs` -- End-to-end test for sidebar search filtering using Playwright against a local server.
- `tests/browser_sidebar_loading.mjs` -- End-to-end test verifying sidebar loading, error, and retry behavior using Playwright.
- `tests/browser_views_panel.mjs` -- Real-browser test of the Board, By repo, and Graph views.
- `tests/browser_work_queue_fallback.mjs` -- End-to-end test verifying the feature list fallback when the work queue module is unavailable.

## checklist

- `tests/checklist-item-number.test.js` -- It tests that a checklist HTML generator assigns sequential 1-based row numbers, handles gaps, ignores IDs, and renders empty states.
- `tests/checklist-open-draw.test.js` -- Five tests verifying openFile behavior with stubbed DOM and fetch in a vm context.

## feature

- `tests/feature-counts.test.js` -- Tests the featureCounts function for status aggregation and search independence.
- `tests/feature-order.test.js` -- Tests for feature ordering utilities including split, rank, sort, and label functions.

## filing

- `tests/filing_baseline_capture.py` -- Runs lint, record_text and file_item over five fixtures to capture baseline output.
- `tests/filing_fixture_ids.py` -- Test fixture providing valid filing identifier combinations for throwaway scripts.

## grill

- `tests/grill-model-label.test.js` -- Tests the renderModelLabel function for various lane and refusal scenarios.
- `tests/grill-proposal-labels.test.js` -- Tests for a function that inserts line breaks before known labels in a string.

## test

- `tests/test_adopt_decide.py` -- The file contains Python unit tests for adopt-or-build decision logic including record_decision, held keys, open_questions, decide, and courtesy_star.
- `tests/test_adopt_picks.py` -- The file contains Python unit tests for the adopt_picks module covering refusals, limits, exclusions, and command line handling.
- `tests/test_adopt_task.py` -- Tests the adopt endpoint that links an unfiled checklist item to an existing task.
- `tests/test_app.py` -- Tests for server/app.py using Flask's test client on a temp features folder with plain unittest.
- `tests/test_checklist.py` -- Tests for the checklist module's parsing, rendering, and operations.
- `tests/test_checklist_deps.py` -- Tests for the normalize_deps function in the checklist dependencies module.
- `tests/test_checklist_items_route.py` -- Tests the checklist items add API route via Flask test client.
- `tests/test_checklist_number.py` -- Tests for the checklist numbering feature.
- `tests/test_checklist_piece_ops.py` -- Tests for checklist piece remove and supersede operations.
- `tests/test_checklist_routes.py` -- Tests for checklist and proposal routes using Flask's test client.
- `tests/test_checklist_save_keeps_links.py` -- Tests that saving a checklist preserves server-assigned task stamps.
- `tests/test_checklist_writer_full_id.py` -- Tests verifying the checklist writer preserves full task IDs without truncation.
- `tests/test_checkoff.py` -- A Python test file with test data and a truncated test method for checkoff functionality.
- `tests/test_critical_read_route.py` -- Tests for the read-only critical route using Flask's test client with mocked dashboard fetch.
- `tests/test_done_leaves_order.py` -- Tests for feature ordering, rank pushing, and done-leaf cleanup logic.
- `tests/test_done_list_order.py` -- Tests for done feature ordering and completion time storage logic.
- `tests/test_failure_states.py` -- Tests for failure states parsing and checklist gate enforcement.
- `tests/test_feature_search_route.py` -- Tests the feature search route, run lifecycle, and event stream using a fake search script.
- `tests/test_features_route.py` -- Tests for the features reorder API endpoint in the Flask server.
- `tests/test_file_next.py` -- A Python unittest module testing file_next.py and the manager's file-next outcome.
- `tests/test_file_next_carry_hold.py` -- Tests that file-next holds filing until a replacing carry merges, then files the next item, using mocked dependencies.
- `tests/test_file_next_critical.py` -- Tests critical feature prioritization logic for file-next functionality.
- `tests/test_file_next_ownership.py` -- It defines four unit tests verifying file_next.next_unit behavior for FF-6 ownership and passed-over notes.
- `tests/test_file_with_deps.py` -- Tests for filing checklist items with dependency chains.
- `tests/test_filing.py` -- The file contains Python unittest tests for a filing module, including a docstring, imports, a base class, and lint tests.
- `tests/test_filing_routes.py` -- Tests for the server's filing API routes using Flask's test client.
- `tests/test_foreign_dependson.py` -- Tests for filtering foreign dependencies and linting inline repository titles.
- `tests/test_goal_tags.py` -- Tests for GET/POST /api/features/<slug>/goals endpoints with temp folders and mocked dependencies.
- `tests/test_grill.py` -- A Python test file containing unittest classes and methods for server/core/grill.py functionality.
- `tests/test_grill_events.py` -- It contains Python unit tests for grill stream events with stubbed model calls.
- `tests/test_grill_interviewer_kill.py` -- Tests for interviewer kill event handling, retry routing, and failed session responses.
- `tests/test_grill_master_repo_candidates.py` -- Tests for grill.master_repo_candidates: directories under the repos root that have a repos.yaml regular file at their top.
- `tests/test_grill_model.py` -- Tests for the grill model choice logic and the grill agent startup behavior.
- `tests/test_grill_principles.py` -- It is a Python test file containing unit tests for principles loading and seed building with mocked chat and file system operations.
- `tests/test_grill_proposal.py` -- Tests for item grills and checklist-diff proposals in server/core/grill.py.
- `tests/test_grill_retry.py` -- Tests grill retry behavior after a failed cloud round.
- `tests/test_grill_retry_url.py` -- Tests verifying the gRetry function uses the correct API path with a session ID placeholder.
- `tests/test_grill_rounds.py` -- Unit tests for grill round parsing, reading, and answer writing.
- `tests/test_grill_routes.py` -- Tests grill and repo routes via Flask test client with mocked chat and temp repos.
- `tests/test_grill_session_route.py` -- Tests the grill session API route for retrieving saved sessions and transcripts.
- `tests/test_grillbot_answer.py` -- Tests for grillbot answer module parsing, hard-stop flags and bot-or-owner decision.
- `tests/test_grillbot_prompt.py` -- Tests for the grillbot answer prompt builder function.
- `tests/test_grillbot_rules.py` -- Tests for grillbot rules loading, validation, and prompt rendering.
- `tests/test_inline_scripts_parse.py` -- Validates inline JavaScript syntax in HTML using node --check.
- `tests/test_license_overrides.py` -- A Python unittest file testing read, write, and validation logic for license overrides using temporary directories.
- `tests/test_manager.py` -- The file contains Python unittest test cases for a server manager module including decision logic and queue processing tests.
- `tests/test_manager_drain.py` -- A Python test file with two test classes for manager drain performance and unfiled task isolation.
- `tests/test_manager_effective_mode.py` -- A Python test file containing unit and integration tests for the effective_mode function with environment variable overrides.
- `tests/test_manager_friction.py` -- Tests for the friction template, validator, draft, and duplicate check.
- `tests/test_manager_ledger.py` -- Tests for the per-feature manager ledger module.
- `tests/test_manager_modes_map.py` -- Tests for the manager's modes map in tick JSON output.
- `tests/test_manager_recent.py` -- Tests for server/core/manager.py:_recent: one corrupt ledger line must not hide the intents after it.
- `tests/test_mark_done.py` -- Tests for marking checklist items done and undoing them via core functions and API routes.
- `tests/test_merge_trigger.py` -- Tests the merge-triggered check-off sweep on GET /api/features.
- `tests/test_milestone_field.py` -- Tests for parsing, writing, and querying the milestone field on checklist items.
- `tests/test_milestone_grill.py` -- Tests the grill milestone feature for checklist operations and protocol compliance.
- `tests/test_mixed_states_fixture.py` -- Tests computeProgress against a mixed-states fixture
- `tests/test_no_nested_feature_forge.py` -- Verifies no tracked files exist under feature-forge/ and the archived copies remain.
- `tests/test_not_registered_api.py` -- Tests for the not-registered API behaviour including the 409 handler, POST /api/repos/create, GET /api/repos registered flags and GET /api/repos/unregistered.
- `tests/test_order_moves.py` -- Tests order move recording, route handling, and undo functionality.
- `tests/test_order_routes.py` -- Tests for order routes using Flask test client with faked network and per-test temp folders.
- `tests/test_page.py` -- It contains Python unittest tests verifying web/index.html's script contents and structure.
- `tests/test_parallel_files.py` -- Tests for files_of parsing and depends_transitively reachability in parallel_files.
- `tests/test_piece_repo_override.py` -- Tests per-piece repository routing and override functionality.
- `tests/test_pins.py` -- Tests for the owner pins feature covering pinning, unpinning, and order routing.
- `tests/test_prior_art.py` -- Tests for the prior art markdown parser
- `tests/test_prior_art_panel.py` -- Tests for prior art panel parsing, state loading, and answer recording.
- `tests/test_prior_art_proposals.py` -- Tests for prior art proposals feature listing and adoption workflow.
- `tests/test_progress.py` -- Tests the computeProgress function using a mixed-states checklist fixture.
- `tests/test_progress_compute_return_shape.py` -- Tests the return shape and values of the computeProgress function.
- `tests/test_progress_merge_first.py` -- Tests for progress computation with merge-first logic and state precedence rules.
- `tests/test_proposals.py` -- Unit tests for proposal dismissal logic and checklist module integration.
- `tests/test_proposals_routes.py` -- Unit tests asserting HTTP status codes, JSON responses, and JSONL record appending for proposal routes.
- `tests/test_rank_changes.py` -- Pytest tests for rank changes routes using a temp features folder and mocked rank push.
- `tests/test_rank_push.py` -- Tests for pushing owner feature order to Agent Manager without network.
- `tests/test_rank_push_on_create.py` -- Tests that create_feature pushes the order to Agent Manager and that a failed push never fails the create.
- `tests/test_refile.py` -- The file contains Python unittests for the refile_lost function with a checklist fixture and a fake queue.
- `tests/test_repo_create.py` -- A Python unittest file testing the server core repo creation module with a fake command runner and temporary directories.
- `tests/test_repo_create_routes.py` -- Tests for Flask repo creation routes with mocked dependencies.
- `tests/test_repo_create_visibility.py` -- Tests for POST /api/repos/create visibility handling with fake command runner and registry.
- `tests/test_repo_line_routing.py` -- It contains Python unittests for piece_repo.named_repo and filing.file_item routing by a Repo line.
- `tests/test_repo_picker_skip.py` -- Tests that the repo picker lists agent-manager-pipeline-ops but skips scratch folders.
- `tests/test_repo_steps.py` -- A Python test file with two test classes covering a repo steps API endpoint and HTML page content.
- `tests/test_research_kind.py` -- Tests verify create_feature accepts kind research, defaults to feature, and rejects unknown kinds before folder creation.
- `tests/test_resolve_scan_session.py` -- Tests the scan session optimization that caches queue folder listings across multiple task resolution lookups.
- `tests/test_resolve_task.py` -- Tests for task ID resolution with exact, prefix, and title matching.
- `tests/test_reuse.py` -- It contains a Python unittest module testing a reuse recommendation function with mock patches and temporary directories.
- `tests/test_search_utils.py` -- Tests for the extract_words function and STOPWORDS constant in search_utils.
- `tests/test_sidebar_loading.py` -- Tests verifying sidebar loading state and error handling in the web interface.
- `tests/test_sidebar_loading_browser.py` -- Runs a Node script to verify sidebar loading behavior in a browser.
- `tests/test_similar_link_colour.py` -- Verifies similar feature links meet WCAG 4.5:1 contrast on dark and light themes.
- `tests/test_stall.py` -- A Python test file for server stall logic and the GET /api/features stall field.
- `tests/test_startup_sync.py` -- Tests for background startup sync behavior and health endpoints.
- `tests/test_static_serving.py` -- Tests static file serving including JS, CSS, traversal prevention, and index.html handling.
- `tests/test_status.py` -- The file contains Python unittest code testing server status synchronization logic with sample checklist data and test fixtures.
- `tests/test_status_replaced_links.py` -- The file contains Python unit tests for replaced_links and _replacement functions in server/core/status.py.
- `tests/test_status_routes.py` -- Tests the feature sync API route using Flask test client and temp project queue.
- `tests/test_store.py` -- Tests for server/core/store.py covering creation, safe paths, history copies, checklist parsing and status derivation.
- `tests/test_sync_all.py` -- Tests the sync_all feature for ticking merged tasks on board and library load.
- `tests/test_sync_cross_repo.py` -- Tests for cross-pipeline task sync behavior with documented stamp fallback quirks.
- `tests/test_tab_script.py` -- Tests the featureforge dashboard tab script via node vm against stubs.
- `tests/test_tag_routes.py` -- Tests for tag-related API routes using plain unittest.
- `tests/test_tags.py` -- It contains Python unittest cases for store module tag parsing, listing, matching, aggregation, and setting functions.
- `tests/test_unregistered_repos.py` -- Tests for unregistered repos listing, filtering, sorting, and mtime memoization.
- `tests/test_views.py` -- Tests for board columns, by-repo roll-up, and dependency-graph SVG views.
- `tests/test_views_routes.py` -- Tests for view routes in server/app.py using Flask's test client with plain unittest.

## other

- `tests/chain-view.test.js` -- Tests the chainHtml function that renders task chains in the checklist interface.
- `tests/checkoff-view.test.js` -- Tests for the done-note logic and HTML sweep rendering in the checkoff view module.
- `tests/conftest.py` -- Provides shared pytest fixtures that stub model selection and block network access.
- `tests/file_handler_error.test.js` -- Tests the displayError function for handling various HTTP response scenarios.
- `tests/lost-work.test.js` -- Tests for the lost work tag, state text, and refile button rendering functions.
- `tests/page-script-syntax.test.js` -- Tests that web/index.html inline scripts and all web/ JS files parse without syntax errors.
- `tests/prior-art-view.test.js` -- Tests the prior-art-view module's HTML rendering functions.
- `tests/stall-view.test.js` -- Tests for the stall-view module's rendering, filtering, and HTML output.
- `tests/title-filter.test.js` -- Tests for the title-filter module's case-insensitive filtering and edge case handling.
- `tests/work-queue-fallback.test.js` -- A test file that verifies a work-queue loader behavior and checks HTML for a fallback note.
<!-- wiki-index:end -->
