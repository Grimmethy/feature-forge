"""Derive the ordered repo-setup steps still to do from three booleans.

Pure: stores nothing and does no I/O. A step is listed only while its condition is unmet, with done: False.
"""
from typing import TypedDict


class Step(TypedDict):
    id: str
    label: str
    done: bool


_STEP_DEFS = (
    ("register", "Register repo"),
    ("pipeline", "Create pipeline folder"),
)


def derive_steps(folderExists: bool, registered: bool, hasPipelineFolder: bool) -> list[Step]:
    """Return the remaining steps in order. folderExists does not gate output in this step."""
    unmet = {
        "register": not registered,
        "pipeline": not hasPipelineFolder,
    }
    return [
        {"id": step_id, "label": label, "done": False}
        for step_id, label in _STEP_DEFS
        if unmet[step_id]
    ]
