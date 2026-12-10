"""Drop dependsOn entries that name a task in another repo.

An Agent Manager task can only be satisfied by a dependency found in its own pipeline
directory, so a dependsOn pointing at another repo's task waits forever. Pure functions only:
no I/O, no globals, inputs are not mutated.
"""
from __future__ import annotations


def _norm(repo: str | None) -> str | None:
    if repo is None:
        return None
    repo = repo.strip().lower()
    return repo or None


def filter_foreign_deps(deps: list[tuple[str, str | None]], target_repo: str, label: str) -> tuple[list[str], list[str]]:
    """`deps` is a list of (task_id, dep_repo_or_None). Returns (kept_task_ids, warnings).

    - dep repo known and different from target: dropped, with a warning naming the task and both repos.
    - dep repo unknown: kept, with a warning (dropping it could lose a real ordering constraint).
    - same repo: kept silently (same-repo chains keep their order).
    """
    target = _norm(target_repo)
    kept: list[str] = []
    warnings: list[str] = []
    for task_id, dep_repo in deps:
        dep = _norm(dep_repo)
        if dep is None:
            kept.append(task_id)
            warnings.append(f"{label}: dependsOn {task_id} kept, its repo is unknown")
        elif dep == target:
            kept.append(task_id)
        else:
            warnings.append(
                f"{label}: dropped dependsOn {task_id} (repo {dep}); it is in another repo than "
                f"{target} and the pipeline cannot wait on it"
            )
    return kept, warnings
