# Codebase Map

Where each file of feature-forge is, and what it is for. Written once by the wiki index from git's file list; add or correct
rows by hand. The last column of each table, Context, holds wiki links only.

## Section 1 — root folder

| File | What it is for | Context |
|---|---|---|
| `.gitignore` | Excludes virtual environments, caches, and build artifacts from version control. | [[doc/index/feature-forge-root]] |
| `AGENTS.md` | Repository navigation guide documenting file locations and archive conventions. | [[doc/index/feature-forge-root]] |
| `LICENSE` | It grants MIT license terms for Grimmethy's software to users and distributors. | [[doc/index/feature-forge-root]] |
| `README.md` | A local tool that converts feature descriptions into task plans and tracks them to merge. | [[doc/index/feature-forge-root]] |
| `register.js` | A placeholder entry point for the Feature Forge Flask app that is currently a no-op. | [[doc/index/feature-forge-root]] |
| `requirements.txt` | Defines Python dependencies for a web application with testing and HTTP client libraries. | [[doc/index/feature-forge-root]] |
| `run.sh` | Bootstraps a Python virtual environment, installs dependencies, and launches the FeatureForge server. | [[doc/index/feature-forge-root]] |

## Section 2 — `Docs/`

| File | What it is for | Context |
|---|---|---|
| `Docs/GRILL_PROTOCOL.md` | A protocol for collaborative feature design with structured checklist output. | [[doc/index/feature-forge-docs]] |
| `Docs/grill-tier-routing.md` | Documents intended grill tier routing behavior for agent-manager and feature-forge. | [[doc/index/feature-forge-docs]] |
| `Docs/CHANGE_REVIEW_CANDIDATES.md` | Tracks code changes needing review to prevent regressions. | [[doc/index/feature-forge-docs]] |
| `Docs/DESIGN.md` | Design document for the Feature Forge project, a Flask-based feature management tool. | [[doc/index/feature-forge-docs]] |
| `Docs/FUNCTION_LENGTH_CANDIDATES.md` | Lists candidate refactorings to split the long create_app function into smaller pieces. | [[doc/index/feature-forge-docs]] |

## Section 3 — `Docs/archive/nested-feature-forge/src/`

| File | What it is for | Context |
|---|---|---|
| `Docs/archive/nested-feature-forge/src/deps-parser.js` | Parses and formats feature-forge dependency strings in the slug-hashFF-number format. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src]] |
| `Docs/archive/nested-feature-forge/src/next-claimable-task.js` | Evaluates whether a task is claimable by verifying all cross-repo dependencies are resolved. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src]] |

## Section 4 — `Docs/archive/nested-feature-forge/src/pipeline/`

| File | What it is for | Context |
|---|---|---|
| `Docs/archive/nested-feature-forge/src/pipeline/deps-resolver.js` | Resolves cross-entry dependencies and checks if referenced entries exist in a feature-forge pipeline. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src-pipeline]] |
| `Docs/archive/nested-feature-forge/src/pipeline/file-hold.js` | Checks if task dependencies are satisfied before allowing a file operation in the feature-forge pipeline. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src-pipeline]] |
| `Docs/archive/nested-feature-forge/src/pipeline/lookup-across-repos.js` | Cross-repo task lookup utility providing getTaskById for searching tasks across repositories. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src-pipeline]] |

## Section 5 — `Docs/archive/nested-feature-forge/src/ui/`

| File | What it is for | Context |
|---|---|---|
| `Docs/archive/nested-feature-forge/src/ui/item.html` | HTML template for rendering a checklist item with manual mark-done functionality and a confirmation dialog. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src-ui]] |
| `Docs/archive/nested-feature-forge/src/ui/item.js` | Handles manual mark-done and undo interactions for checklist items. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-src-ui]] |

## Section 6 — `Docs/archive/nested-feature-forge/tests/`

| File | What it is for | Context |
|---|---|---|
| `Docs/archive/nested-feature-forge/tests/test_deps_parser.py` | Tests for dependency parsing and formatting functions in the feature-forge module. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-tests]] |
| `Docs/archive/nested-feature-forge/tests/test_file_hold.py` | Tests for the canFile dependency-checking function in the feature-forge pipeline. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-tests]] |
| `Docs/archive/nested-feature-forge/tests/cross-repo-dependency.test.js` | Tests the isClaimable function for cross-repo task dependency resolution. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-tests]] |
| `Docs/archive/nested-feature-forge/tests/ui-mark-done.test.js` | Tests for marking checklist items as done and undoing that action. | [[doc/index/feature-forge-docs-archive-nested-feature-forge-tests]] |

## Section 7 — `client/data/`

| File | What it is for | Context |
|---|---|---|
| `client/data/rank-changes.ts` | Client data layer for fetching and undoing rank changes via server API endpoints. | [[doc/index/feature-forge-client-data]] |

## Section 8 — `scripts/`

| File | What it is for | Context |
|---|---|---|
| `scripts/cleanup_done_order.py` | Removes Done features from features/order.json and pushes ranks once. | [[doc/index/feature-forge-scripts]] |
| `scripts/resolve_truncated_ids.py` | Lists checklist items whose task IDs required fallback resolution. | [[doc/index/feature-forge-scripts]] |

## Section 9 — `server/`

| File | What it is for | Context |
|---|---|---|
| `server/app.py` | Flask app defining HTTP routes for the Feature Forge API. | [[doc/index/feature-forge-server]] |
| `server/merge_trigger.py` | Detects new merge rows in push ledgers and triggers a project sweep. | [[doc/index/feature-forge-server]] |
| `server/test_grill_proposal_errors.py` | Tests that a grill proposal with a malformed dependency returns a 400 JSON error. | [[doc/index/feature-forge-server]] |

## Section 10 — `server/core/`

| File | What it is for | Context |
|---|---|---|
| `server/core/adopt_cases.py` | Records adopt-or-build decisions for features as idempotent JSONL cases. | [[doc/index/feature-forge-server-core]] |
| `server/core/adopt_pending.py` | Manages a marker file tracking which feature adoption questions await owner responses. | [[doc/index/feature-forge-server-core]] |
| `server/core/checklist.py` | Applies proposed checklist changes safely with all-or-nothing semantics and history. | [[doc/index/feature-forge-server-core]] |
| `server/core/checklist_deps.py` | Normalizes and validates checklist dependency identifiers from form text or API lists. | [[doc/index/feature-forge-server-core]] |
| `server/core/checklist_guard.py` | Validates that checklist items with task, filed, or merged tags are preserved unchanged across edits. | [[doc/index/feature-forge-server-core]] |
| `server/core/checklist_pieces.py` | Helpers to split and join checklist item bodies into piece blocks. | [[doc/index/feature-forge-server-core]] |
| `server/core/grill.py` | Manages interview sessions with an AI model to gather feature requirements. | [[doc/index/feature-forge-server-core]] |
| `server/core/grill_model.py` | Selects the LLM provider for a Grill session based on local and cloud availability. | [[doc/index/feature-forge-server-core]] |
| `server/core/grill_rounds.py` | Parses grill round files, reads unanswered questions, and writes owner answers. | [[doc/index/feature-forge-server-core]] |
| `server/core/grill_seed.py` | Generates a repo documentation section and depth-limited file tree for a grill seed prompt. | [[doc/index/feature-forge-server-core]] |
| `server/core/manager.py` | It manages filed feature tasks by watching their status and taking one of eight closed outcomes. | [[doc/index/feature-forge-server-core]] |
| `server/core/manager_friction.py` | Generates, drafts, validates and deduplicates friction task records for the feature manager. | [[doc/index/feature-forge-server-core]] |
| `server/core/manager_ledger.py` | Append-only JSONL ledger tracking feature state, friction, hits, gates, and decisions. | [[doc/index/feature-forge-server-core]] |
| `server/core/piece_repo.py` | Parses and strips per-piece repo overrides from feature checklist text. | [[doc/index/feature-forge-server-core]] |
| `server/core/piece_repo_lint.py` | Validates piece-declared repos against their actual file targets and flags inline repo markers in titles. | [[doc/index/feature-forge-server-core]] |
| `server/core/piece_routing.py` | Routes feature pieces to repos and summarizes the routing results. | [[doc/index/feature-forge-server-core]] |
| `server/core/piece_size_lint.py` | Advisory lint that warns when a piece spans multiple files or names large files or long functions. | [[doc/index/feature-forge-server-core]] |
| `server/core/prior_art.py` | Parses prior-art.md files into structured data for the search pipeline. | [[doc/index/feature-forge-server-core]] |
| `server/core/prior_art_panel.py` | Generates the prior art panel data for a feature page. | [[doc/index/feature-forge-server-core]] |
| `server/core/prior_art_proposals.py` | Builds a prioritized list of prior-art proposals with adoption status for each feature. | [[doc/index/feature-forge-server-core]] |
| `server/core/proposal_dependency_error.py` | Validates proposal dependencies to reject piece-level references before resolution. | [[doc/index/feature-forge-server-core]] |
| `server/core/proposal_labels.py` | Splits labelled proposal lines onto separate lines for downstream validation. | [[doc/index/feature-forge-server-core]] |
| `server/core/proposal_resolve.py` | Resolves add ops in a proposal by assigning ids and validating dependencies in order. | [[doc/index/feature-forge-server-core]] |
| `server/core/proposal_titles.py` | Normalises proposal titles by stripping prefixes and validating length and comment marks. | [[doc/index/feature-forge-server-core]] |
| `server/core/rank_changes.py` | Reads today's rank moves from a JSONL file and undoes a rank change by restoring the old position. | [[doc/index/feature-forge-server-core]] |
| `server/core/rank_push.py` | Sends non-done feature ranks to the dashboard API and records the push result. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_archive_rules.py` | Tests for archive rules module using mocked git subprocess calls. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_carried.py` | Tests the carried-by-hand mark feature for checklist items and pieces. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_chain_view.py` | Tests the chain_steps function for ordering and filtering task steps. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_checklist_add_item.py` | Tests for checklist item creation including unit, integration, and route-level validation. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_checklist_deps.py` | Unit tests for the checklist dependency normalization and validation functions. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_checklist_pieces.py` | Tests for checklist piece splitting, joining, and label generation. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_grill_seed.py` | Tests for grill_seed module's docs_section and tree_lines helpers. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_proposal_labels.py` | Tests for proposal label normalization and checklist application. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_proposal_resolve.py` | Tests for the proposal resolution logic that assigns ids and resolves dependencies. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_proposal_titles.py` | Tests for normalising proposal titles including prefix stripping and length validation. | [[doc/index/feature-forge-server-core]] |
| `server/core/test_readiness_checks.py` | Tests the readiness warnings function for content pieces. | [[doc/index/feature-forge-server-core]] |
| `server/core/archive_rules.py` | Pure helpers for archive rules including owner drop detection and git ancestor checks. | [[doc/index/feature-forge-server-core]] |
| `server/core/checkoff.py` | Sweeps every feature to tick items that are done but were never logged. | [[doc/index/feature-forge-server-core]] |
| `server/core/courtesy_star.py` | Stars GitHub repos used or adapted by the FF-5 system. | [[doc/index/feature-forge-server-core]] |
| `server/core/failure_states.py` | Parses and validates a failure states line for a checklist item. | [[doc/index/feature-forge-server-core]] |
| `server/core/feature_search_runner.py` | Manages prior-art feature search runs via file-based state and a process queue. | [[doc/index/feature-forge-server-core]] |
| `server/core/file_next.py` | Decides which unfiled checklist unit to file next for a managed feature. | [[doc/index/feature-forge-server-core]] |
| `server/core/filing.py` | Filing checklist items as Agent Manager tasks with linting and dependency tracking. | [[doc/index/feature-forge-server-core]] |
| `server/core/foreign_deps.py` | Filters out cross-repo task dependencies to prevent infinite waits in pipeline execution. | [[doc/index/feature-forge-server-core]] |
| `server/core/order_sync.py` | Manages feature priority order by removing completed items and re-adding reopened ones. | [[doc/index/feature-forge-server-core]] |
| `server/core/parallel_files.py` | Pure helpers for parsing file lists and checking transitive dependencies between pieces. | [[doc/index/feature-forge-server-core]] |
| `server/core/pins.py` | Manages pinned feature positions in a JSON file to keep them at fixed order slots. | [[doc/index/feature-forge-server-core]] |
| `server/core/principles.py` | Loads owner principles from a shared index or skill file for a seed. | [[doc/index/feature-forge-server-core]] |
| `server/core/proposals.py` | Helpers for recording proposal dismissals in a JSONL log to prevent re-reading dismissed proposals. | [[doc/index/feature-forge-server-core]] |
| `server/core/readiness_checks.py` | Readiness checks that return warnings for pieces before filing. | [[doc/index/feature-forge-server-core]] |
| `server/core/refile.py` | Creates new tasks for lost work items and points their checklist lines at them. | [[doc/index/feature-forge-server-core]] |
| `server/core/repo_create.py` | Creates new feature repos with git init, GitHub push, registry entry, pipeline setup, and wiki indexing. | [[doc/index/feature-forge-server-core]] |
| `server/core/resolve_task.py` | Resolves partial task IDs to full IDs by searching pipeline queues and archives. | [[doc/index/feature-forge-server-core]] |
| `server/core/reuse.py` | Reuses existing entries and tasks to avoid duplicating work before filing new ones. | [[doc/index/feature-forge-server-core]] |
| `server/core/search_utils.py` | Extracts and deduplicates search tokens from text, handling backtick-quoted phrases and stripping punctuation. | [[doc/index/feature-forge-server-core]] |
| `server/core/stall.py` | Computes stall colours for features based on queue state and activity age. | [[doc/index/feature-forge-server-core]] |
| `server/core/startup_sync.py` | Runs a one-time sync in a background thread after the server starts listening. | [[doc/index/feature-forge-server-core]] |
| `server/core/status.py` | Syncs filed items with their Agent Manager task states and records merge timing. | [[doc/index/feature-forge-server-core]] |
| `server/core/store.py` | Manages feature files and metadata for a Markdown-based feature store. | [[doc/index/feature-forge-server-core]] |
| `server/core/views.py` | Read-only views for a library board, repo roll-up, and dependency graph. | [[doc/index/feature-forge-server-core]] |

## Section 11 — `server/grill/`

| File | What it is for | Context |
|---|---|---|
| `server/grill/prompt.py` | Returns the Feature Forge grill session system prompt with dependency constraints. | [[doc/index/feature-forge-server-grill]] |

## Section 12 — `server/routes/`

| File | What it is for | Context |
|---|---|---|
| `server/routes/rank_changes.py` | Serves API endpoints to list and undo feature rank changes. | [[doc/index/feature-forge-server-routes]] |

## Section 13 — `server/templates/`

| File | What it is for | Context |
|---|---|---|
| `server/templates/review_proposal.html` | A template displaying validation messages for a proposal review page. | [[doc/index/feature-forge-server-templates]] |

## Section 14 — `server/tests/`

| File | What it is for | Context |
|---|---|---|
| `server/tests/test_courtesy_star.py` | Tests for the courtesy star feature that stars GitHub repos on adopt. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_create.py` | Tests for the checked for duplicates section of request.md. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_create_integration.py` | Integration test for the Create feature form duplicate-checking flow. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_file_item_once.py` | Tests that two overlapping file_item calls queue only one task. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_filing_baseline.py` | Tests for the record_text output of server/core/filing.py. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_grill.py` | Tests for the grill module's prompt tightening and length handling. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_merge_trigger.py` | Tests for the merge sweep trigger that detects new merges in a ledger file. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_no_plan_tab.py` | Tests that the plan tab is omitted from the feature tree API regardless of plan.md presence. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_piece_repo_lint.py` | Tests for piece repo linting and parsing logic. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_piece_size_lint.py` | Tests for the piece size linting module that checks file sizes in task rows. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_search.py` | Tests for the two search modes of the GET /api/search endpoint and store.search_features. | [[doc/index/feature-forge-server-tests]] |
| `server/tests/test_similar.py` | Tests for the similar features API endpoint and related feature matching logic. | [[doc/index/feature-forge-server-tests]] |

## Section 15 — `src/`

| File | What it is for | Context |
|---|---|---|
| `src/progress.py` | Computes pipeline progress metrics from pieces without timers or I/O. | [[doc/index/feature-forge-src]] |
| `src/progress.test.py` | Contract tests for the computeProgress function in src/progress.py | [[doc/index/feature-forge-src]] |

## Section 16 — `src/pipeline/`

| File | What it is for | Context |
|---|---|---|
| `src/pipeline/lookup-across-repos.js` | Resolves tasks by UUID across all registered repos to verify prerequisites and inspect status. | [[doc/index/feature-forge-src-pipeline]] |

## Section 17 — `task-logs/`

| File | What it is for | Context |
|---|---|---|
| `task-logs/adhoc-carried-by-hand-an-unfiled-item-can-adopt-a-task-that-already-exists-in-its-repo-1797344532553.json` | Logs of a manually carried task to add an adopt-task feature to a checklist app. | [[doc/index/feature-forge-task-logs]] |

## Section 18 — `tests/`

| File | What it is for | Context |
|---|---|---|
| `tests/browser_checklist_panel.mjs` | End-to-end Playwright test of the checklist panel UI and its fake chat plugin integration. | [[doc/index/feature-forge-tests]] |
| `tests/browser_create_repo.mjs` | End-to-end Playwright test verifying the Create repo button workflow. | [[doc/index/feature-forge-tests]] |
| `tests/browser_filing_panel.mjs` | End-to-end Playwright test of the filing panel UI behavior. | [[doc/index/feature-forge-tests]] |
| `tests/browser_filing_server.py` | A throwaway server for tests that fakes filing and repo operations. | [[doc/index/feature-forge-tests]] |
| `tests/browser_grill_panel.mjs` | Real-browser test of the repo chooser and grill panel against a fake chat plugin. | [[doc/index/feature-forge-tests]] |
| `tests/browser_grill_reopen.mjs` | End-to-end test verifying the Grill panel session reopen behavior at 375px viewport width. | [[doc/index/feature-forge-tests]] |
| `tests/browser_milestone_filter.mjs` | Playwright test verifying the milestone filter UI on mobile and desktop viewports. | [[doc/index/feature-forge-tests]] |
| `tests/browser_phone_layout.mjs` | Playwright test verifying phone and desktop layout behavior with mocked server data. | [[doc/index/feature-forge-tests]] |
| `tests/browser_pieces_panel.mjs` | Real-browser test verifying the sub-pieces panel rendering under checklist rows. | [[doc/index/feature-forge-tests]] |
| `tests/browser_proposals_panel.mjs` | Real-browser test of the Proposals panel's ranking, dismissal, and outward request flows. | [[doc/index/feature-forge-tests]] |
| `tests/browser_proposals_server.py` | A throwaway server for testing the browser proposals panel. | [[doc/index/feature-forge-tests]] |
| `tests/browser_search_now.mjs` | End-to-end Playwright test of the prior-art search feature with a fake server. | [[doc/index/feature-forge-tests]] |
| `tests/browser_sidebar_filter.mjs` | End-to-end test for sidebar search filtering using Playwright against a local server. | [[doc/index/feature-forge-tests]] |
| `tests/browser_sidebar_loading.mjs` | End-to-end test verifying sidebar loading, error, and retry behavior using Playwright. | [[doc/index/feature-forge-tests]] |
| `tests/browser_views_panel.mjs` | Real-browser test of the Board, By repo, and Graph views. | [[doc/index/feature-forge-tests]] |
| `tests/browser_work_queue_fallback.mjs` | End-to-end test verifying the feature list fallback when the work queue module is unavailable. | [[doc/index/feature-forge-tests]] |
| `tests/feature-counts.test.js` | Tests the featureCounts function for status aggregation and search independence. | [[doc/index/feature-forge-tests]] |
| `tests/feature-order.test.js` | Tests for feature ordering utilities including split, rank, sort, and label functions. | [[doc/index/feature-forge-tests]] |
| `tests/filing_baseline_capture.py` | Runs lint, record_text and file_item over five fixtures to capture baseline output. | [[doc/index/feature-forge-tests]] |
| `tests/filing_fixture_ids.py` | Test fixture providing valid filing identifier combinations for throwaway scripts. | [[doc/index/feature-forge-tests]] |
| `tests/test_adopt_task.py` | Tests the adopt endpoint that links an unfiled checklist item to an existing task. | [[doc/index/feature-forge-tests]] |
| `tests/test_app.py` | Tests the Flask app routes using a temporary features folder and a mocked URL opener. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist.py` | Tests for the checklist module's parsing, rendering, and operations. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_deps.py` | Tests for the normalize_deps function in the checklist dependencies module. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_items_route.py` | Tests the checklist items add API route via Flask test client. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_number.py` | Tests for the checklist numbering feature. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_piece_ops.py` | Tests for checklist piece remove and supersede operations. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_routes.py` | Tests for checklist and proposal routes using Flask's test client. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_save_keeps_links.py` | Tests that saving a checklist preserves server-assigned task stamps. | [[doc/index/feature-forge-tests]] |
| `tests/test_checklist_writer_full_id.py` | Tests verifying the checklist writer preserves full task IDs without truncation. | [[doc/index/feature-forge-tests]] |
| `tests/test_checkoff.py` | Tests the done-by-another-task rule and checkoff sweep with temp fixtures. | [[doc/index/feature-forge-tests]] |
| `tests/test_done_leaves_order.py` | Tests for feature ordering, rank pushing, and done-leaf cleanup logic. | [[doc/index/feature-forge-tests]] |
| `tests/test_done_list_order.py` | Tests for done feature ordering and completion time storage logic. | [[doc/index/feature-forge-tests]] |
| `tests/test_failure_states.py` | Tests for failure states parsing and checklist gate enforcement. | [[doc/index/feature-forge-tests]] |
| `tests/test_feature_search_route.py` | Tests the feature search route, run lifecycle, and event stream using a fake search script. | [[doc/index/feature-forge-tests]] |
| `tests/test_features_route.py` | Tests for the features reorder API endpoint in the Flask server. | [[doc/index/feature-forge-tests]] |
| `tests/test_file_next.py` | Tests for the file-next module that decides which unit to feed next per managed feature. | [[doc/index/feature-forge-tests]] |
| `tests/test_file_with_deps.py` | Tests for filing checklist items with dependency chains. | [[doc/index/feature-forge-tests]] |
| `tests/test_filing.py` | Tests for the server/core/filing module's linting, task text, and filing logic. | [[doc/index/feature-forge-tests]] |
| `tests/test_filing_routes.py` | Tests for the server's filing API routes using Flask's test client. | [[doc/index/feature-forge-tests]] |
| `tests/test_foreign_dependson.py` | Tests for filtering foreign dependencies and linting inline repository titles. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill.py` | Tests for the grill module covering repo indexing, seeding, and chat sessions. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_events.py` | Tests for grill stream events with stubbed model calls. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_interviewer_kill.py` | Tests for interviewer kill event handling, retry routing, and failed session responses. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_model.py` | Tests for the grill model choice logic and the grill agent startup behavior. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_principles.py` | Tests for the Grill principles loader and seed builder. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_proposal.py` | Tests for item grills and checklist-diff proposals in server/core/grill.py. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_retry.py` | Tests grill retry behavior after a failed cloud round. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_retry_url.py` | Tests verifying the gRetry function uses the correct API path with a session ID placeholder. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_rounds.py` | Unit tests for grill round parsing, reading, and answer writing. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_routes.py` | Tests for grill and repo routes using Flask test client with mocked dependencies. | [[doc/index/feature-forge-tests]] |
| `tests/test_grill_session_route.py` | Tests the grill session API route for retrieving saved sessions and transcripts. | [[doc/index/feature-forge-tests]] |
| `tests/test_grillbot_answer.py` | Tests for grillbot answer module parsing, hard-stop flags and bot-or-owner decision. | [[doc/index/feature-forge-tests]] |
| `tests/test_grillbot_prompt.py` | Tests for the grillbot answer prompt builder function. | [[doc/index/feature-forge-tests]] |
| `tests/test_grillbot_rules.py` | Tests for grillbot rules loading, validation, and prompt rendering. | [[doc/index/feature-forge-tests]] |
| `tests/test_inline_scripts_parse.py` | Validates inline JavaScript syntax in HTML using node --check. | [[doc/index/feature-forge-tests]] |
| `tests/test_manager.py` | Tests for the server manager module covering decision logic and tick operations. | [[doc/index/feature-forge-tests]] |
| `tests/test_manager_drain.py` | Tests for manager drain performance and unfiled task isolation. | [[doc/index/feature-forge-tests]] |
| `tests/test_manager_effective_mode.py` | Tests for the manager's effective_mode function and its integration with tick. | [[doc/index/feature-forge-tests]] |
| `tests/test_manager_friction.py` | Tests for the friction template, validator, draft, and duplicate check. | [[doc/index/feature-forge-tests]] |
| `tests/test_manager_ledger.py` | Tests for the per-feature manager ledger module. | [[doc/index/feature-forge-tests]] |
| `tests/test_manager_modes_map.py` | Tests for the manager's modes map in tick JSON output. | [[doc/index/feature-forge-tests]] |
| `tests/test_mark_done.py` | Tests for marking checklist items done and undoing them via core functions and API routes. | [[doc/index/feature-forge-tests]] |
| `tests/test_merge_trigger.py` | Tests the merge-triggered check-off sweep on GET /api/features. | [[doc/index/feature-forge-tests]] |
| `tests/test_milestone_field.py` | Tests for parsing, writing, and querying the milestone field on checklist items. | [[doc/index/feature-forge-tests]] |
| `tests/test_milestone_grill.py` | Tests the grill milestone feature for checklist operations and protocol compliance. | [[doc/index/feature-forge-tests]] |
| `tests/test_mixed_states_fixture.py` | Tests computeProgress against a mixed-states fixture | [[doc/index/feature-forge-tests]] |
| `tests/test_no_nested_feature_forge.py` | Verifies no tracked files exist under feature-forge/ and the archived copies remain. | [[doc/index/feature-forge-tests]] |
| `tests/test_not_registered_api.py` | Tests for the not-registered API behavior including 409 handling and repository registration flags. | [[doc/index/feature-forge-tests]] |
| `tests/test_order_routes.py` | Tests for order feature routes using Flask test client with mocked network calls. | [[doc/index/feature-forge-tests]] |
| `tests/test_page.py` | Static checks of web/index.html verifying wiring, no timers, and no blocking dialogs. | [[doc/index/feature-forge-tests]] |
| `tests/test_parallel_files.py` | Tests for files_of parsing and depends_transitively reachability in parallel_files. | [[doc/index/feature-forge-tests]] |
| `tests/test_piece_repo_override.py` | Tests per-piece repository routing and override functionality. | [[doc/index/feature-forge-tests]] |
| `tests/test_pins.py` | Tests for the owner pins feature covering pinning, unpinning, and order routing. | [[doc/index/feature-forge-tests]] |
| `tests/test_prior_art.py` | Tests for the prior art markdown parser | [[doc/index/feature-forge-tests]] |
| `tests/test_prior_art_panel.py` | Tests for prior art panel parsing, state loading, and answer recording. | [[doc/index/feature-forge-tests]] |
| `tests/test_prior_art_proposals.py` | Tests for prior art proposals feature listing and adoption workflow. | [[doc/index/feature-forge-tests]] |
| `tests/test_progress.py` | Tests the computeProgress function using a mixed-states checklist fixture. | [[doc/index/feature-forge-tests]] |
| `tests/test_progress_compute_return_shape.py` | Tests the return shape and values of the computeProgress function. | [[doc/index/feature-forge-tests]] |
| `tests/test_progress_merge_first.py` | Tests for progress computation with merge-first logic and state precedence rules. | [[doc/index/feature-forge-tests]] |
| `tests/test_proposals.py` | Unit tests for proposal dismissal logic and checklist module integration. | [[doc/index/feature-forge-tests]] |
| `tests/test_rank_changes.py` | Tests for server/core/rank_changes.py functions today_moves and undo_move. | [[doc/index/feature-forge-tests]] |
| `tests/test_rank_push.py` | Tests for pushing owner feature order to Agent Manager without network. | [[doc/index/feature-forge-tests]] |
| `tests/test_refile.py` | Tests the refile module for recovering lost work items from a checklist. | [[doc/index/feature-forge-tests]] |
| `tests/test_repo_create.py` | Tests for the repo creation module using a fake command runner and temp folders. | [[doc/index/feature-forge-tests]] |
| `tests/test_repo_create_routes.py` | Tests for Flask repo creation routes with mocked dependencies. | [[doc/index/feature-forge-tests]] |
| `tests/test_repo_picker_skip.py` | Tests that the repo picker lists agent-manager-pipeline-ops but skips scratch folders. | [[doc/index/feature-forge-tests]] |
| `tests/test_resolve_scan_session.py` | Tests the scan session optimization that caches queue folder listings across multiple task resolution lookups. | [[doc/index/feature-forge-tests]] |
| `tests/test_resolve_task.py` | Tests for task ID resolution with exact, prefix, and title matching. | [[doc/index/feature-forge-tests]] |
| `tests/test_reuse.py` | Tests the reuse module for recommending existing entries over new ones. | [[doc/index/feature-forge-tests]] |
| `tests/test_search_utils.py` | Tests for the extract_words function and STOPWORDS constant in search_utils. | [[doc/index/feature-forge-tests]] |
| `tests/test_sidebar_loading.py` | Tests verifying sidebar loading state and error handling in the web interface. | [[doc/index/feature-forge-tests]] |
| `tests/test_sidebar_loading_browser.py` | Runs a Node script to verify sidebar loading behavior in a browser. | [[doc/index/feature-forge-tests]] |
| `tests/test_similar_link_colour.py` | Verifies similar feature links meet WCAG 4.5:1 contrast on dark and light themes. | [[doc/index/feature-forge-tests]] |
| `tests/test_stall.py` | Tests for server stall logic and the stall field of the features API. | [[doc/index/feature-forge-tests]] |
| `tests/test_startup_sync.py` | Tests for background startup sync behavior and health endpoints. | [[doc/index/feature-forge-tests]] |
| `tests/test_static_serving.py` | Tests static file serving including JS, CSS, traversal prevention, and index.html handling. | [[doc/index/feature-forge-tests]] |
| `tests/test_status.py` | Tests for server/core/status.py covering task sync, timing, and state reporting. | [[doc/index/feature-forge-tests]] |
| `tests/test_status_routes.py` | Tests the feature sync API route using Flask test client and temp project queue. | [[doc/index/feature-forge-tests]] |
| `tests/test_store.py` | Tests for server/core/store.py covering feature creation, duplicate handling, and path safety. | [[doc/index/feature-forge-tests]] |
| `tests/test_sync_all.py` | Tests the sync_all feature for ticking merged tasks on board and library load. | [[doc/index/feature-forge-tests]] |
| `tests/test_sync_cross_repo.py` | Tests for cross-pipeline task sync behavior with documented stamp fallback quirks. | [[doc/index/feature-forge-tests]] |
| `tests/test_tab_script.py` | Tests the featureforge dashboard tab script via node vm against stubs. | [[doc/index/feature-forge-tests]] |
| `tests/test_tag_routes.py` | Tests for tag-related API routes using plain unittest. | [[doc/index/feature-forge-tests]] |
| `tests/test_tags.py` | Tests for tag parsing, matching, listing, and setting in the feature store. | [[doc/index/feature-forge-tests]] |
| `tests/test_unregistered_repos.py` | Tests for unregistered repos listing, filtering, sorting, and mtime memoization. | [[doc/index/feature-forge-tests]] |
| `tests/test_views.py` | Tests for board columns, by-repo roll-up, and dependency-graph SVG views. | [[doc/index/feature-forge-tests]] |
| `tests/test_views_routes.py` | Tests for Flask view routes using unittest. | [[doc/index/feature-forge-tests]] |
| `tests/chain-view.test.js` | Tests the chainHtml function that renders task chains in the checklist interface. | [[doc/index/feature-forge-tests]] |
| `tests/checkoff-view.test.js` | Tests for the done-note logic and HTML sweep rendering in the checkoff view module. | [[doc/index/feature-forge-tests]] |
| `tests/conftest.py` | Provides shared pytest fixtures that stub model selection and block network access. | [[doc/index/feature-forge-tests]] |
| `tests/file_handler_error.test.js` | Tests the displayError function for handling various HTTP response scenarios. | [[doc/index/feature-forge-tests]] |
| `tests/grill-model-label.test.js` | Tests the renderModelLabel function for various lane and refusal scenarios. | [[doc/index/feature-forge-tests]] |
| `tests/lost-work.test.js` | Tests for the lost work tag, state text, and refile button rendering functions. | [[doc/index/feature-forge-tests]] |
| `tests/page-script-syntax.test.js` | Tests that web/index.html inline scripts and all web/ JS files parse without syntax errors. | [[doc/index/feature-forge-tests]] |
| `tests/prior-art-view.test.js` | Tests the prior-art-view module's HTML rendering functions. | [[doc/index/feature-forge-tests]] |
| `tests/stall-view.test.js` | Tests for the stall-view module's rendering, filtering, and HTML output. | [[doc/index/feature-forge-tests]] |
| `tests/title-filter.test.js` | Tests for the title-filter module's case-insensitive filtering and edge case handling. | [[doc/index/feature-forge-tests]] |

## Section 19 — `tests/browser/`

| File | What it is for | Context |
|---|---|---|
| `tests/browser/grill-panel-model.check.js` | End-to-end test of the Grill panel model badge, override, and refusal behavior. | [[doc/index/feature-forge-tests-browser]] |

## Section 20 — `tests/fixtures/`

| File | What it is for | Context |
|---|---|---|
| `tests/fixtures/fake-feature-search.js` | A fake feature-search script used in FF-4 tests that waits for a control file to determine its exit behavior. | [[doc/index/feature-forge-tests-fixtures]] |
| `tests/fixtures/feature-forge-checklist.md` | A development checklist tracking Feature Forge implementation tasks and their completion status. | [[doc/index/feature-forge-tests-fixtures]] |
| `tests/fixtures/mixed-states-checklist.json` | Test fixture defining mixed-state pieces and their expected checklist counts and exclusions. | [[doc/index/feature-forge-tests-fixtures]] |
| `tests/fixtures/per_piece_repo_checklist.md` | A fixture defining per-piece repository overrides for testing. | [[doc/index/feature-forge-tests-fixtures]] |

## Section 21 — `tools/`

| File | What it is for | Context |
|---|---|---|
| `tools/__init__.py` | an empty file | [[doc/index/feature-forge-tools]] |

## Section 22 — `tools/grillbot/`

| File | What it is for | Context |
|---|---|---|
| `tools/grillbot/__init__.py` | an empty file | [[doc/index/feature-forge-tools-grillbot]] |
| `tools/grillbot/answer.py` | Parses bot replies, flags sensitive topics, and decides whether the bot or owner answers. | [[doc/index/feature-forge-tools-grillbot]] |
| `tools/grillbot/prompt.py` | Builds a prompt for an LLM to answer questions using provided rules and examples. | [[doc/index/feature-forge-tools-grillbot]] |
| `tools/grillbot/rules.py` | Parses and renders grillbot design rules for use in prompts. | [[doc/index/feature-forge-tools-grillbot]] |

## Section 23 — `ui/`

| File | What it is for | Context |
|---|---|---|
| `ui/featureforge-tab.js` | Renders the Feature Forge dashboard tab by starting or embedding its server in an iframe. | [[doc/index/feature-forge-ui]] |

## Section 24 — `web/`

| File | What it is for | Context |
|---|---|---|
| `web/feature-counts.js` | Counts features by status into buckets for UI pill display. | [[doc/index/feature-forge-web]] |
| `web/feature-order.js` | Pure helpers for sidebar feature ordering, ranking, and sync state. | [[doc/index/feature-forge-web]] |
| `web/grill-model-label.js` | Renders a model label string for the Grill panel UI from model info. | [[doc/index/feature-forge-web]] |
| `web/grill-working-state.js` | Renders a grill working state UI with a CSS-only timer and a one-shot backstop timeout. | [[doc/index/feature-forge-web]] |
| `web/checkoff-view.js` | Generates HTML and text for check-off features in a task management interface. | [[doc/index/feature-forge-web]] |
| `web/critical-client.js` | Provides a browser and Node client for dashboard critical-state API endpoints. | [[doc/index/feature-forge-web]] |
| `web/index.html` | A feature tracking and management web interface with drag-and-drop, search, and status visualization. | [[doc/index/feature-forge-web]] |
| `web/lost-work.js` | Generates UI tags and buttons for tasks whose work was lost during sync. | [[doc/index/feature-forge-web]] |
| `web/milestone-filter.js` | Filters a checklist by milestone number, held status, or no milestone. | [[doc/index/feature-forge-web]] |
| `web/prior-art-view.js` | Renders the prior art panel and proposals list for feature adoption decisions. | [[doc/index/feature-forge-web]] |
| `web/stall-view.js` | Utility for rendering stall status colors, filters, and text on a feature board. | [[doc/index/feature-forge-web]] |
| `web/title-filter.js` | Filters sidebar feature lists by case-insensitive substring matching on title, slug, or repo. | [[doc/index/feature-forge-web]] |
| `web/work-queue-adapter.js` | Host adapter for the work-queue list that manages features, ordering, and filtering. | [[doc/index/feature-forge-web]] |

## Section 25 — `web/tests/`

| File | What it is for | Context |
|---|---|---|
| `web/tests/checklist-card-width.test.js` | Verifies CSS rules for responsive layout of a checklist card in an HTML file. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/checklist-draw-error.test.js` | Tests checklist rendering including error handling when drawing fails. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/file-chain-button.test.js` | Tests the file-first refusal button that chains dependency filing. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/file-confirm.test.js` | Tests the file confirmation dialog behavior and HTML generation in the web application. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/grill-busy-send.test.js` | Tests the Ctrl+Enter keydown handler in the Grill answer box. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/grill-error-text.test.js` | Validates the Grill panel error text formatting and gstream integration. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/grill-markers.test.js` | Verifies the gStripMarkers function strips markers from grill panel replies. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/grill-save.test.js` | Tests the Grill panel save handler by extracting it from index.html and running it in a sandbox. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/grill-state.test.js` | Node test suite verifying HTML attributes and JavaScript functions for a grill panel interface. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/repo-button-busy.test.js` | Tests the repo button behavior during repo chooser loading and error states. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/repo-created-heading.test.js` | Tests the rcDone function and its invocation order in the create repo flow. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/work-queue-adapter.test.js` | Tests the work-queue adapter's five functions for fetching, sorting, and reordering features. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/work-queue-vendor.test.js` | Tests the pinned work-queue vendor copy for completeness and correct browser and module behavior. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/add-item-focus.test.js` | Tests the add-item handler's focus and value transfer during page redraw. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/create-busy.test.js` | Tests the new feature form create button disabling and duplicate prevention. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/critical-controls.test.js` | Tests for critical-state client behavior and HTML wiring. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/milestone-filter.test.js` | Tests the milestone filter module and verifies its HTML output and integration with the page. | [[doc/index/feature-forge-web-tests]] |
| `web/tests/new-feature-form.test.js` | Tests for the similar-features list and duplicate-feature prompt in the new feature form. | [[doc/index/feature-forge-web-tests]] |

## Section 26 — `web/vendor/`

| File | What it is for | Context |
|---|---|---|
| `web/vendor/README.md` | Documents the vendored work-queue module and how to update it. | [[doc/index/feature-forge-web-vendor]] |

## Section 27 — `web/vendor/work-queue/`

| File | What it is for | Context |
|---|---|---|
| `web/vendor/work-queue/list-paging.js` | Paging, filtering, and ordering helpers for a unified work queue list. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/list-renderer.js` | Generates HTML for a work queue list view including filter chips, rows, and actions. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/list-view.css` | Styles the work-queue list view for phone viewports with severity colors and interactive row elements. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/list-view.js` | Wires a host adapter to a list renderer and paging helpers for a work queue. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/LICENSE` | Declares MIT licensing terms for the work-queue software package. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/VERSION` | Tracks the version of the work queue module. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/index.js` | Assembles the WorkQueue module from parts and exports it for Node or browser use. | [[doc/index/feature-forge-web-vendor-work-queue]] |
| `web/vendor/work-queue/row-model.js` | Orders work queue rows for display with severity, nesting, and blocking logic. | [[doc/index/feature-forge-web-vendor-work-queue]] |
