# Feature Forge

Local feature-planning tool. You describe a feature; a grill session (Agent Manager chat plugin, read-only access to the target repo) turns it into a plan and a checklist of self-contained tasks; Feature Forge files the tasks into Agent Manager and tracks them to merged. Every feature stays in the library, Done ones included.

Status: in daily use, and still changing. It runs as a tab inside the [Agent Manager](https://github.com/Grimmethy/agent-manager) dashboard. Port: 7466 (127.0.0.1).

## What it does

- **Library and board:** every feature with its state, repo, goals and progress, with search over titles and text.
- **Grill:** a model interviews you about a feature and proposes changes to its checklist. You see the changes before you apply them.
- **Checklist:** self-contained tasks with their dependencies, a graph of them, and checks on a task's text before it is filed.
- **Filing and tracking:** tasks go to Agent Manager's queue, and each one is ticked off when it is merged.
- **Order:** features are ranked by goals, and you can pin one to a place.
- **Prior art:** looks for existing projects that already do part of the job, so a feature can build on them.

Design and decisions: `Docs/DESIGN.md`.

## Requirements

- Python 3 (with `venv` support)

## Run

```
./run.sh
```

This creates `.venv` if it is missing, installs `requirements.txt`, and starts the server. Open `http://127.0.0.1:7466`. The server binds to 127.0.0.1 only. To use another port, set `FEATUREFORGE_PORT`, for example `FEATUREFORGE_PORT=8000 ./run.sh`; the default is 7466.

## Test

Run `./run.sh` once to create `.venv` and install dependencies, then run:

```
.venv/bin/pytest tests/
```

## License

MIT, see `LICENSE`.
