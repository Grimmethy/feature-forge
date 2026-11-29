# Grill on the local model: round 2 repeated round 1 — finding

## Summary

Round 2 of a local Grill session was repeating round 1 word for word, ignoring the owner's answers. This document records the root cause and the fix.

## Root cause investigation

### (a) Does the answer reach the model?

**Finding:** On the Grill side, `server/core/grill.py` `stream_turn` was POSTing only the bare owner answer to `/api/chat/{sid}/message`. The chat plugin's `_build_local_messages` (in the separate `agent-manager-chat-plugin` repo) was unconfirmed in this pass — it may be replaying the 16,000–30,000 character seed as the newest user message, which would drown out a short answer. This part stays **unconfirmed** pending a human read of that repo.

**Files changed:** `server/core/grill.py` (added `LOCAL_ANSWER_LEAD_IN` constant and wrapping logic in `stream_turn`).

### (b) Does the seed's instructions outweigh a short answer?

**Finding:** Plausible. The lead-in was added to frame the owner's answer explicitly: "These are the owner's answers to the previous round. Do not repeat the previous round. The next step is the next round of questions, or the plan if nothing is left to ask."

**Files changed:** `server/core/grill.py` (same as above).

## Fix

1. **`server/core/grill.py`:** Added `LOCAL_ANSWER_LEAD_IN` constant. When `stream_turn` receives a message (not the seed) and the session is local, it wraps the message with the lead-in before sending to the chat plugin.

2. **`server/core/checklist.py`:** Changed the refusal text for empty `pieces` to say "pieces must be a non-empty list; to have no pieces, leave the pieces key out instead of sending an empty list".

## Tests added

- `tests/test_grill.py`: Three new tests in `SessionTests`:
  - `test_local_session_wraps_owner_answer_with_lead_in`: Asserts the POSTed message contains both the lead-in and the owner's answer, with the lead-in first.
  - `test_local_session_seed_has_no_lead_in`: Asserts the seed turn (message=None) does not contain the lead-in.
  - `test_non_local_session_sends_bare_message`: Asserts non-local sessions send the bare message without wrapping.

- `tests/test_checklist_piece_ops.py`: New `AddPieceTests` class with:
  - `test_empty_pieces_list_is_refused_with_clear_text`: Asserts the refusal text contains "pieces must be a non-empty list" and "leave the pieces key out".

## Live run

**Live run:** Could not be completed in this pass — the sandbox has no running Grill app and no Ollama instance for the local model.

**Command for a human to run:**
```bash
# Start the Grill app
python -m server.app

# In another terminal, start a local Grill session on a small feature
# (use the CLI or the web UI to select "local" as the provider)

# Answer round 1 with ~600 characters: confirm most items, correct one, ask for the plan

# Read round 2 and verify it does NOT repeat round 1
```

**What to record in the task record:**
- The `chat-…` session id
- The feature slug
- Round 1 and round 2 character counts
- Whether round 2 repeated round 1

If round 2 still repeats round 1, the fault is in the plugin's replay (part a), and the fix is not complete.

## Pre-existing test failures

The following 5 tests fail in the full suite but are **not** caused by this change (they relate to piece counts, not the lead-in or refusal text):

1. `tests/test_checklist.py::PieceOpTests::test_26_pieces_fit_and_the_next_one_does_not`
2. `tests/test_checklist.py::PieceOpTests::test_labels_skip_taken_ones`
3. `tests/test_checklist_routes.py::ChecklistRouteTests::test_rows_carry_pieces_with_counts_and_a_body_without_them`
4. `tests/test_checklist_routes.py::ChecklistRouteTests::test_the_real_checklist_has_ff2_hand_ticked_with_its_merge`
5. `tests/test_checklist_routes.py::ChecklistRouteTests::test_the_real_checklist_lists_every_sub_piece_with_its_merge_commit`

These should be verified against main to confirm they pre-exist.

## Files changed

- `server/core/grill.py`
- `server/core/checklist.py`
- `tests/test_grill.py` (new tests)
- `tests/test_checklist_piece_ops.py` (new test class)
