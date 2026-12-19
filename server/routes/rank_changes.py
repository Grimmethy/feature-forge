"""Route handlers for rank changes.

Registers two endpoints on a Flask Blueprint::

    bp = Blueprint('rank_changes', __name__)
    # GET  /api/rank-changes       -> today's moves
    # POST /api/rank-changes/undo  -> undo a move

Register on the app with ``app.register_blueprint(bp)``.
"""
from __future__ import annotations

import os
from pathlib import Path

from flask import Blueprint, jsonify, request

from server.core.rank_changes import today_moves, undo_move

bp = Blueprint("rank_changes", __name__)

MOVES_ENV = "PIPELINE_OPS_MOVES_PATH"
MOVES_DEFAULT = os.path.expanduser("~/.local/state/pipeline-ops/feature-rank-moves.jsonl")


def _moves_path() -> str:
    return os.path.expanduser(os.environ.get(MOVES_ENV, MOVES_DEFAULT))


@bp.route("/api/rank-changes", methods=["GET"])
def get_rank_changes():
    """Return today's rank moves (newest first)."""
    moves = today_moves(_moves_path())
    return jsonify(moves)


@bp.route("/api/rank-changes/undo", methods=["POST"])
def undo_rank_change():
    """Undo a rank change: post old position and create a pin."""
    body = request.get_json(silent=True) or {}
    entry_id = body.get("entry_id")
    old_rank = body.get("old_rank")
    if not entry_id or old_rank is None:
        return jsonify({"status": "error", "error": "entry_id and old_rank are required"}), 400
    result = undo_move(entry_id, int(old_rank))
    status_code = 200 if result.get("status") == "success" else 500
    return jsonify(result), status_code
