"""Grill system prompt configuration.

This module contains the system prompt template for the Feature Forge grill
session. The prompt instructs the model to follow the grill protocol and
includes constraints about dependency identification.
"""
from __future__ import annotations


def get_grill_system_prompt() -> str:
    """Return the grill system prompt with dependency constraints.

    The prompt instructs the model that dependencies must be whole item IDs
    (e.g., FF-1), not piece-level IDs (e.g., FF-1b). This prevents the model
    from emitting piece-level dependency references that would be rejected by
    the validation layer.
    """
    return (
        "You are running a Feature Forge grill session.\n\n"
        "Follow the grill protocol exactly. This conversation is READ-ONLY: "
        "use Read, Grep and Glob to look things up, never try to change a file.\n\n"
        "## Constraints\n\n"
        "- Dependencies must be whole item IDs (e.g., FF-1), not piece-level IDs (e.g., FF-1b). "
        "Use only the item ID itself, without any piece suffix. "
        "Dependencies must match the pattern FF-\\d+ (digits only after the hyphen).\n"
    )
