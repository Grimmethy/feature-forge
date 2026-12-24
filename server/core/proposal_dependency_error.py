"""Proposal dependency validation errors.

This module provides :class:`ProposalDependencyError` and a :func:`validate_deps`
helper that rejects piece-level dependency references (e.g. ``FF-1a``) before
they reach the resolver.  The grill prompt instructs the model that deps must
be whole-item IDs (``FF-\\d+``); this guard catches the common slip where the
model appends a piece suffix.
"""
from __future__ import annotations

import re

_PIECE_DEP_RE = re.compile(r"^FF-\d+[a-z]+$")


class ProposalDependencyError(ValueError):
    """Raised when a proposal dependency is not a whole item ID.

    The model is instructed to use whole-item IDs (``FF-\\d+``); this error
    fires when a dependency looks like a piece-level reference (e.g.
    ``FF-1a``) instead.
    """


def validate_deps(deps: list[str]) -> None:
    """Raise :class:`ProposalDependencyError` if any dep is piece-level.

    Parameters
    ----------
    deps:
        The raw dependency list from an ``add`` op.

    Raises
    ------
    ProposalDependencyError
        When any dep matches ``FF-\\d+[a-z]+`` (a piece-level reference).
    """
    for dep in deps:
        if _PIECE_DEP_RE.match(str(dep)):
            raise ProposalDependencyError(
                f"the proposal names {dep} as a dependency; "
                f"dependencies must be whole items like FF-1"
            )
