"""Route handlers for rank changes.

    GET  /api/rank-changes       -> today's moves
    POST /api/rank-changes/undo  -> put an entry back where it was

Registered on the app in server.app.create_app.
"""
from __future__ import annotations

import os
import re

from flask import Blueprint, current_app, jsonify, request

from server.core.pins import PinError
from server.core.rank_changes import UnknownEntry, today_moves, undo_move

bp = Blueprint("rank_changes", __name__)

MOVES_ENV = "PIPELINE_OPS_MOVES_PATH"
MOVES_DEFAULT = os.path.expanduser("~/.local/state/pipeline-ops/feature-rank-moves.jsonl")

_WHOLE_NUMBER = re.compile(r"-?\d+")


def _moves_path() -> str:
    return os.path.expanduser(os.environ.get(MOVES_ENV, MOVES_DEFAULT))


def _whole(value):
    """int for a whole number (or numeric string), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and _WHOLE_NUMBER.fullmatch(value):
        try:
            return int(value)
        except ValueError:  # digit string past Python's int-conversion limit
            return None
    return None


def _parse_undo_body(body):
    """Returns (slug, old_rank, old_index, None) or (None, None, None, message)."""
    bad = (None, None, None)
    if not isinstance(body, dict):
        return (*bad, "request body must be a JSON object")
    slug = body.get("entry_id", body.get("slug"))
    if not isinstance(slug, str) or not slug.strip():
        return (*bad, "entry_id must be a non-empty string")
    old_rank = old_index = None
    if body.get("old_rank") is not None:
        old_rank = _whole(body["old_rank"])
        if old_rank is None:
            return (*bad, "old_rank must be a whole number")
    if body.get("old_index") is not None:
        old_index = _whole(body["old_index"])
        if old_index is None or old_index < 0:
            return (*bad, "old_index must be a whole number, zero or more")
    if old_rank is None and old_index is None:
        return (*bad, "old_rank or old_index is required")
    return slug, old_rank, old_index, None


@bp.route("/api/rank-changes", methods=["GET"])
def get_rank_changes():
    """Return today's rank moves (newest first)."""
    return jsonify(today_moves(_moves_path()))


@bp.route("/api/rank-changes/undo", methods=["POST"])
def undo_rank_change():
    """Put the entry back where it was and pin it there."""
    slug, old_rank, old_index, error = _parse_undo_body(request.get_json(silent=True))
    if error is not None:
        return jsonify({"status": "error", "error": error}), 400
    root = current_app.config["FEATURE_ROOT"]
    try:
        result = undo_move(root, slug, old_rank, old_index)
    except UnknownEntry as exc:
        return jsonify({"status": "error", "error": str(exc)}), 400
    except PinError as exc:
        return jsonify({"status": "error", "error": str(exc)}), 409
    return jsonify(result), 200
