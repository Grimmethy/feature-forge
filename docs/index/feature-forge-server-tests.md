# feature-forge: server/tests/

<!-- wiki-index:start -->
Back to the [[doc/index/feature-forge|repo map]].

## test

- `server/tests/test_checklist_item_refusals.py` -- Tests POST /api/features/<slug>/checklist/items refusals, verifying status codes and error responses.
- `server/tests/test_courtesy_star.py` -- Tests for the courtesy star feature that stars GitHub repos on adopt.
- `server/tests/test_create.py` -- Tests for the checked for duplicates section of request.md.
- `server/tests/test_create_integration.py` -- Integration test for the Create feature form duplicate-checking flow.
- `server/tests/test_file_item_once.py` -- Tests that two overlapping file_item calls queue only one task.
- `server/tests/test_file_pieces_guards.py` -- Unit tests asserting guard-path refusal messages and zero queue calls for filing._file_pieces.
- `server/tests/test_filing_baseline.py` -- It defines expected output strings and unittest cases verifying the record_text function in server/core/filing.py.
- `server/tests/test_grill.py` -- The file contains Python unit tests for grill.py prompt tightening and length handling.
- `server/tests/test_grill_rounds.py` -- Tests proposal_rounds_from_session with mocked transcript and load_meta, covering round ordering, duplicates, malformed rounds, and retargeting.
- `server/tests/test_merge_trigger.py` -- Tests for the merge sweep trigger that detects new merges in a ledger file.
- `server/tests/test_no_plan_tab.py` -- Tests that the plan tab is omitted from the feature tree API regardless of plan.md presence.
- `server/tests/test_piece_repo_lint.py` -- Tests for piece repo linting and parsing logic.
- `server/tests/test_piece_size_lint.py` -- Tests for the piece size linting module that checks file sizes in task rows.
- `server/tests/test_refusal_retry.py` -- Tests the refusal retry module's blocking and note-clearing functions.
- `server/tests/test_repo_line.py` -- Tests read_repo_line with known names, trailing text, commas, unknown names, and generators.
- `server/tests/test_search.py` -- Tests for the two search modes of the GET /api/search endpoint and store.search_features.
- `server/tests/test_similar.py` -- Tests for the similar features API endpoint and related feature matching logic.
<!-- wiki-index:end -->
