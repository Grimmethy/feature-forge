# Where things live (read before writing code here)

- The UI is `web/index.html` plus `web/*.js`, served by `server/app.py`. UI tests are in `web/tests/`; Python tests are in `tests/` (run them with the repo `.venv` python).
- Never create a `feature-forge/` folder inside this repo: an earlier set of tasks did, nothing loaded it, and later tasks searched only it. Its 11 files are kept in `Docs/archive/nested-feature-forge/`; `tests/test_no_nested_feature_forge.py` fails if a tracked path starts with `feature-forge/` again.
