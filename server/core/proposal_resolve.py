"""Resolve a proposal's chained add ops in order.

A proposal is ``{"ops": [...]}`` with operations of the form documented in
``checklist.py`` (the ``op`` field is one of ``"add"``, ``"change"``,
``"split"``, ``"remove"``, ``"supersede"``).  This module is only concerned
with ``"add"`` ops and the in-order assignment of ids to them.

For each ``"add"`` op in order:

1. The op's id is computed with :func:`checklist.next_free_id` over a working
   copy of the item list (so ids start after the highest existing one and
   increment for every add).
2. The working copy is extended with a stub for the new item carrying that
   id.
3. The op's ``deps`` are resolved against the working copy: every dependency
   must already be present.  A forward or unknown dependency is refused with a
   message that names the op (its shortened title) and the missing id.
4. When the op's title carries an ``"FF-n: "`` prefix (the model's own
   numbering), the resolved id is recorded against that number so callers can
   map back.

The real list is never mutated; the working copy is a local copy.  The
returned mapping lets ``check`` and ``apply`` share the resolved state.
"""
from __future__ import annotations

import re
from typing import Iterable

from . import checklist
from .proposal_dependency_error import ProposalDependencyError, validate_deps

# Strip a leading "FF-n: " (or "FF-n:") from a title.  The model sometimes
# writes the id twice -- once here and once as the assigned id -- so we
# normalise it away before handing the title to the checklist layer.
_FF_PREFIX_RE = re.compile(r"^FF-\d+\s*:\s*")


def _short_title(op: dict) -> str:
    """Return a short human-readable name for an op (its title without prefix)."""
    title = op.get("title") or ""
    return _FF_PREFIX_RE.sub("", str(title)).strip() or f"op {op.get('op')}"


def resolve_proposal(proposal: dict, items: list[dict]) -> dict:
    """Walk ``proposal["ops"]`` in order, assigning ids and resolving deps.

    Parameters
    ----------
    proposal:
        A proposal dict with an ``"ops"`` list.  Only ``"add"`` ops are
        processed; other ops are skipped silently (they are handled elsewhere).
    items:
        The current list of items (the *real* list, not a copy).  This module
        builds a working copy from it and never writes back.

    Returns
    -------
    dict
        ``{"resolved": {op_index: {"id": str, "deps": [str], "title": str}},
          "id_to_op_index": {assigned_id: op_index},
          "order": [op_index, ...]}``
        ``op_index`` is the 0-based position in ``proposal["ops"]``.  The
        resolved ``"id"`` is the one assigned by :func:`checklist.next_free_id`
        over the working copy; ``"deps"`` is the validated dependency list;
        ``"title"`` is the title with any ``FF-n: `` prefix stripped.

    Raises
    ------
    ValueError
        When a dependency cannot be resolved (forward reference or unknown id).
        The message names the op (via :func:`_short_title`) and the missing id.
    """
    ops = proposal.get("ops") or []
    # Build a working copy: a list of dicts with 'id' and 'title' keys, mirroring
    # what checklist.items() returns for the id-resolution step.
    working: list[dict] = list(items)
    # Track which FF-n number (from the model's prefix) maps to which assigned id.
    ff_to_id: dict[str, str] = {}
    resolved: dict[int, dict] = {}
    id_to_op_index: dict[str, int] = {}
    order: list[int] = []

    for idx, op in enumerate(ops):
        if op.get("op") != "add":
            continue
        # Compute the next id over the working copy (never the real list).
        new_id = checklist.next_free_id(working)
        title = _FF_PREFIX_RE.sub("", str(op.get("title") or ""))
        # Record the FF-n prefix -> assigned id mapping for the model's numbering.
        prefix_match = re.match(r"^FF-(\d+)\s*:", str(op.get("title") or ""))
        if prefix_match:
            ff_to_id[f"FF-{prefix_match.group(1)}"] = new_id
        # Validate deps against the working copy.
        raw_deps = op.get("deps") or []
        # Reject piece-level dependency references (e.g. FF-1a) early.
        validate_deps(raw_deps)
        validated_deps: list[str] = []
        for dep in raw_deps:
            dep = str(dep).strip()
            if not dep:
                continue
            if not re.fullmatch(r"FF-\d+", dep):
                raise ProposalDependencyError(
                    f"the proposal names {dep} as a dependency; "
                    f"dependencies must be whole items like FF-1"
                )
            if dep == new_id:
                raise ValueError(
                    f"op {_short_title(op)}: item cannot depend on itself"
                )
            # Check if dep exists in the working copy (already assigned or pre-existing).
            if not _id_present(dep, working):
                raise ValueError(
                    f"op {_short_title(op)}: dependency {dep} does not exist"
                )
            if dep not in validated_deps:
                validated_deps.append(dep)
        # Add the stub to the working copy so subsequent ops can depend on it.
        working.append({"id": new_id, "title": title})
        # Record the resolved state.
        resolved[idx] = {
            "id": new_id,
            "deps": validated_deps,
            "title": title,
        }
        id_to_op_index[new_id] = idx
        order.append(idx)

    return {
        "resolved": resolved,
        "id_to_op_index": id_to_op_index,
        "ff_to_id": ff_to_id,
        "order": order,
    }


def _id_present(id: str, items: list[dict]) -> bool:
    """Check if an id exists in the items list (by 'id' key)."""
    return any(i.get("id") == id for i in items)


def remap_deps(
    proposal: dict, resolution: dict
) -> dict:
    """Replace FF-n prefixes in op titles/deps with assigned ids using ``resolution``.

    This is a convenience helper for callers who want to apply the resolution
    back to the proposal (e.g. for ``apply``).  It does not mutate the input.

    Parameters
    ----------
    proposal:
        The original proposal dict.
    resolution:
        The result of :func:`resolve_proposal`.

    Returns
    -------
    dict
        A new proposal dict with ``"FF-n: "`` prefixes stripped from titles and
        deps replaced with assigned ids where the FF-n matches a known mapping.
    """
    ff_to_id = resolution["ff_to_id"]
    new_ops = []
    for op in proposal.get("ops") or []:
        new_op = dict(op)
        # Strip FF-n prefix from title.
        if "title" in new_op:
            new_op["title"] = _FF_PREFIX_RE.sub("", str(new_op["title"]))
        # Replace deps with assigned ids if they match the FF-n mapping.
        if "deps" in new_op:
            new_deps = []
            for dep in new_op["deps"]:
                dep_str = str(dep).strip()
                mapped = ff_to_id.get(dep_str)
                if mapped:
                    new_deps.append(mapped)
                else:
                    new_deps.append(dep_str)
            new_op["deps"] = new_deps
        new_ops.append(new_op)
    return {**proposal, "ops": new_ops}
