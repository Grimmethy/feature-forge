# feature-forge: server/core/

<!-- wiki-index:start -->
Back to the [[doc/index/feature-forge|repo map]].

## adopt

- `server/core/adopt_cases.py` -- It defines functions to read, query, and record adopt-or-build decisions from JSONL files.
- `server/core/adopt_decide.py` -- It defines functions to classify prior-art rows and record adopt-or-build decisions in JSONL files.
- `server/core/adopt_pending.py` -- Manages a marker file tracking which feature adoption questions await owner responses.
- `server/core/adopt_picks.py` -- A Python module defining functions and constants for managing feature adoption pick records in a JSONL file.

## checklist

- `server/core/checklist.py` -- Applies proposed checklist changes safely with all-or-nothing semantics and history.
- `server/core/checklist_deps.py` -- Normalizes and validates checklist dependency identifiers from form text or API lists.
- `server/core/checklist_guard.py` -- Validates that checklist items with task, filed, or merged tags are preserved unchanged across edits.
- `server/core/checklist_pieces.py` -- Helpers to split and join checklist item bodies into piece blocks.

## grill

- `server/core/grill.py` -- It defines a grill module that runs read-only chat sessions with a model to interview features.
- `server/core/grill_model.py` -- Selects the LLM provider for a Grill session based on local and cloud availability.
- `server/core/grill_rounds.py` -- Parses grill round files, reads unanswered questions, and writes owner answers.
- `server/core/grill_seed.py` -- It defines helpers to read repo docs, build a depth-limited file tree, and load reviewer lessons.

## manager

- `server/core/manager.py` -- It is a Python module defining a feature manager with outcome-based task resolution, mode configuration, and action restrictions.
- `server/core/manager_friction.py` -- Generates, drafts, validates and deduplicates friction task records for the feature manager.
- `server/core/manager_ledger.py` -- It defines a Python module for appending and reading JSONL feature ledger rows with validation and atomic writes.

## order

- `server/core/order_moves.py` -- Records feature order changes to a JSONL file with slug, ranks, actor, and timestamp.
- `server/core/order_sync.py` -- Manages feature priority order by removing completed items and re-adding reopened ones.

## piece

- `server/core/piece_repo.py` -- It defines pure functions to parse and strip per-piece repo overrides from feature checklist piece text.
- `server/core/piece_repo_lint.py` -- Validates piece-declared repos against their actual file targets and flags inline repo markers in titles.
- `server/core/piece_routing.py` -- Routes feature pieces to repos and summarizes the routing results.
- `server/core/piece_size_lint.py` -- Advisory lint that warns when a piece spans multiple files or names large files or long functions.

## prior

- `server/core/prior_art.py` -- Parses prior-art.md files into structured data for the search pipeline.
- `server/core/prior_art_panel.py` -- Defines a panel function that builds a prior-art panel dict from a feature directory.
- `server/core/prior_art_proposals.py` -- Builds a prioritized list of prior-art proposals with adoption status for each feature.

## proposal

- `server/core/proposal_dependency_error.py` -- Validates proposal dependencies to reject piece-level references before resolution.
- `server/core/proposal_labels.py` -- Splits labelled proposal lines onto separate lines for downstream validation.
- `server/core/proposal_resolve.py` -- Resolves add ops in a proposal by assigning ids and validating dependencies in order.
- `server/core/proposal_titles.py` -- Normalises proposal titles by stripping prefixes and validating length and comment marks.

## rank

- `server/core/rank_changes.py` -- Reads rank move history and undoes feature rank changes with pinning.
- `server/core/rank_push.py` -- Sends non-done feature ranks to the dashboard API and records the push result.

## repo

- `server/core/repo_create.py` -- The file defines a RepoCreate class with methods for creating new repositories, including plan, create, and various helper functions for validation and path management.
- `server/core/repo_line.py` -- Reads the first 'repo:' line from text and returns its first token if known.

## test

- `server/core/test_archive_rules.py` -- Tests for archive rules module using mocked git subprocess calls.
- `server/core/test_carried.py` -- Tests the carried-by-hand mark feature for checklist items and pieces.
- `server/core/test_chain_view.py` -- Tests the chain_steps function for ordering and filtering task steps.
- `server/core/test_checklist_add_item.py` -- Tests for checklist item creation including unit, integration, and route-level validation.
- `server/core/test_checklist_deps.py` -- Unit tests for the checklist dependency normalization and validation functions.
- `server/core/test_checklist_pieces.py` -- Tests for checklist piece splitting, joining, and label generation.
- `server/core/test_decisions.py` -- Tests for server/core/decisions.py covering record_decision, carried_decisions, render_carried, and no-IO behavior.
- `server/core/test_delivering_ref.py` -- Unit tests for server.core.delivering_ref using in-memory fakes and a temp dir for build_index.
- `server/core/test_derive_steps.py` -- Tests derive_steps with various boolean inputs and verifies step ordering and keys.
- `server/core/test_grill_seed.py` -- A Python test file containing unittest cases for grill_seed module helpers.
- `server/core/test_prior_art_panel_overrides.py` -- Tests that license overrides modify panel rows and that corrupt override files behave like missing ones.
- `server/core/test_proposal_labels.py` -- Tests for proposal label normalization and checklist application.
- `server/core/test_proposal_resolve.py` -- Tests for the proposal resolution logic that assigns ids and resolves dependencies.
- `server/core/test_proposal_titles.py` -- Tests for normalising proposal titles including prefix stripping and length validation.
- `server/core/test_readiness_checks.py` -- Tests the readiness warnings function for content pieces.
- `server/core/test_status.py` -- The file contains Python unit tests for a status synchronization function with mocked dependencies and assertions on outputs.

## other

- `server/core/archive_rules.py` -- Pure helpers for archive rules including owner drop detection and git ancestor checks.
- `server/core/checkoff.py` -- Sweeps every feature to tick items that are done but were never logged.
- `server/core/courtesy_star.py` -- Stars GitHub repos used or adapted by the FF-5 system.
- `server/core/decisions.py` -- Pure module providing record_decision, carried_decisions, and render_carried helpers for carrying owner decisions across pieces.
- `server/core/delivering_ref.py` -- Resolves a short delivering reference to one task record using only the standard library.
- `server/core/derive_steps.py` -- Returns a list of remaining setup steps based on three boolean flags.
- `server/core/failure_states.py` -- Parses and validates a failure states line for a checklist item.
- `server/core/feature_search_runner.py` -- Manages prior-art feature search runs via file-based state and a process queue.
- `server/core/file_next.py` -- A Python module with docstrings explaining a feature filing trigger and imports for JSON, datetime, and pathlib.
- `server/core/filing.py` -- The file defines a FilingError class, an AdoptConflict exception, a NotRegisteredError exception, a projects_path function, a NEGATION regex, a _negated function, a size_warnings function, a lint function, a FILES_LINE regex, a _files_prose function, and a project_for function.
- `server/core/foreign_deps.py` -- Filters out cross-repo task dependencies to prevent infinite waits in pipeline execution.
- `server/core/goal_tags.py` -- The file defines functions and classes for reading and writing goal tags in feature request files.
- `server/core/license_overrides.py` -- A Python module providing functions to read, write, and remove license override records from a JSON file.
- `server/core/parallel_files.py` -- Pure helpers for parsing file lists and checking transitive dependencies between pieces.
- `server/core/pins.py` -- Manages pinned feature positions in a JSON file to keep them at fixed order slots.
- `server/core/principles.py` -- Reads a principles index and skill file to build a list of principle entries.
- `server/core/proposals.py` -- Helpers for recording proposal dismissals in a JSONL log to prevent re-reading dismissed proposals.
- `server/core/readiness_checks.py` -- Readiness checks that return warnings for pieces before filing.
- `server/core/refile.py` -- It defines refile_lost and helpers to create new tasks for lost work items and pieces.
- `server/core/refusal_retry.py` -- Defines outcome classes and reason codes for refusal retry decisions.
- `server/core/resolve_task.py` -- Resolves partial task IDs to full IDs by searching pipeline queues and archives.
- `server/core/reuse.py` -- Reuses existing entries and tasks to avoid duplicating work before filing new ones.
- `server/core/search_utils.py` -- Extracts and deduplicates search tokens from text, handling backtick-quoted phrases and stripping punctuation.
- `server/core/stall.py` -- The file defines stall color logic for board features with constants, helper functions, and an index builder.
- `server/core/startup_sync.py` -- Runs a one-time sync in a background thread after the server starts listening.
- `server/core/status.py` -- A Python module that syncs checklist items by reading Agent Manager task queues and writing merge status.
- `server/core/store.py` -- A Python module implementing a Markdown-based feature store with atomic file operations and status tracking.
- `server/core/views.py` -- Read-only views for a library board, repo roll-up, and dependency graph.
<!-- wiki-index:end -->
