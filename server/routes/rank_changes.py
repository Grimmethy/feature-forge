"""Route handlers for rank changes.

Registers two endpoints on a Flask Blueprint::

    bp = Blueprint('rank_changes', __name__)
    # GET  /api/rank-changes       -> today's moves
    # POST /api/rank-changes/undo  -> undo a move

Register on the app with ``app.register_blueprint(bp)``.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from flask import Blueprint, jsonify, request

from server.core.rank_changes import today_moves, undo_move

bp = Blueprint("rank_changes", __name__)

MOVES_ENV = "PIPELINE_OPS_MOVES_PATH"
MOVES_DEFAULT = os.path.expanduser("~/.local/state/pipeline-ops/feature-rank-moves.jsonl")

_WHOLE_NUMBER = re.compile(r"-?\d+")


def _moves_path() -> str:
    return os.path.expanduser(os.environ.get(MOVES_ENV, MOVES_DEFAULT))


def _parse_undo_body(body):
    """Validate the undo request body.

    Returns (entry_id, old_rank, None) on success, or (None, None, message)
    with a plain sentence describing the first problem found.
    """
    if not isinstance(body, dict):
        return None, None, "request body must be a JSON object"
    entry_id = body.get("entry_id")
    old_rank = body.get("old_rank")
    if entry_id is None or old_rank is None:
        return None, None, "entry_id and old_rank are required"
    if not isinstance(entry_id, str) or not entry_id.strip():
        return None, None, "entry_id must be a non-empty string"
    if isinstance(old_rank, bool):
        return None, None, "old_rank must be a whole number"
    if isinstance(old_rank, int):
        return entry_id, old_rank, None
    if isinstance(old_rank, str) and _WHOLE_NUMBER.fullmatch(old_rank):
        return entry_id, int(old_rank), None
    return None, None, "old_rank must be a whole number"


@bp.route("/api/rank-changes", methods=["GET"])
def get_rank_changes():
    """Return today's rank moves (newest first)."""
    moves = today_moves(_moves_path())
    return jsonify(moves)


@bp.route("/api/rank-changes/undo", methods=["POST"])
def undo_rank_change():
    """Undo a rank change: post old position and create a pin."""
    body = request.get_json(silent=True)
    entry_id, old_rank, error = _parse_undo_body(body)
    if error is not None:
        return jsonify({"status": "error", "error": error}), 400
    result = undo_move(entry_id, old_rank)
    status_code = 200 if result.get("status") == "success" else 500
    return jsonify(result), status_code
