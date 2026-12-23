# feature-forge: server/

<!-- wiki-index:start -->
Back to the [[doc/index/feature-forge|repo map]].

## files

- `server/app.py` -- Flask app defining routes and helpers for the Feature Forge HTTP API on 127.0.0.1:7466.
- `server/merge_trigger.py` -- Detects new merge rows in push ledgers and triggers a project sweep.
- `server/test_grill_proposal_errors.py` -- Tests that a grill proposal with a malformed dependency returns a 400 JSON error.
<!-- wiki-index:end -->
