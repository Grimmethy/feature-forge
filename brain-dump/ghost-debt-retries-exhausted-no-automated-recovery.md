# Ghost debt: "retries-exhausted" failure class has no automated recovery

## Raw entry

A task reached a human-only escalation with no re-admission bucket or signature matching it.

- Site: `reject-retry-check:retry-cap-exhausted`
- Task: `adhoc-at-375-px-the-chat-pill-covers-the-new-button-and-part-of-the-status-filter-chips-1797767200407`
- Failure signature: `7bbccc5e143cadb640cf99acb2201d453fee0b0a`

## Rejection reason

REJECT [category: criterion-not-checked]. Criterion 3 required running `pytest --import-mode=importlib` in `server/tests`. pytest was not installed, and `pip` and `pip3` were unavailable. The draft instead ran `python3 -m unittest server.tests.test_phone_header_clearance`, which is a different runner from the one the task mandates. The test file is a unittest module, so it does not exercise the `--import-mode=importlib` path.

## Scope note

The named mechanisms (`reject-retry-check.js`, `needs-clarification-triage.js`, the `retry-cap-exhausted` site) were not found in the accessible repo. The gap is therefore not confirmed here. This note only records the ghost debt.

## Human decision needed

A deterministic recovery path must be chosen for the `retries-exhausted` class: either a `needs-clarification-triage`-style bucket, or a `reject-retry-check`-style forbidden-path re-admission. Until that path exists, a human must requeue this class by hand.

## Related notes

- `retry-cap-design`
- `apply-retry-check-require-stale`

Note: neither related note exists in this repository at the time of writing. They are recorded here as intended links only.
