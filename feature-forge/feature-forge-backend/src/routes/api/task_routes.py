"""Route handlers for task and item pause/resume operations.

Provides HTTP endpoints for pausing and resuming tasks and items:
- POST /api/task/adhoc/<id>/pause - Pause (archive) a task
- POST /api/task/archived/<id>/resume - Resume an archived task
- POST /feature-forge/items/<id>/pause - Pause a checklist item
- POST /feature-forge/items/<id>/resume - Resume a paused item
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from services.task_service import (
    pause_task,
    resume_task,
    pause_item,
    resume_item,
    TaskNotFoundError,
    ItemNotFoundError,
    TaskServiceError,
)

task_bp = Blueprint("task_pause_resume", __name__)


@task_bp.route("/api/task/adhoc/<task_id>/pause", methods=["POST"])
def pause_adhoc_task(task_id: str):
    """Pause (archive) a task from the adhoc queue.

    Query params:
        reason (required): Reason for pausing the task.

    Returns:
        200: Task paused successfully with updated info.
        400: Missing or invalid reason parameter.
        404: Task not found.
        500: Internal server error.
    """
    reason = request.args.get("reason", "").strip()
    if not reason:
        return jsonify({"error": "reason query parameter is required"}), 400

    try:
        result = pause_task(task_id, reason)
        return jsonify(result), 200
    except TaskNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except TaskServiceError as e:
        return jsonify({"error": str(e)}), 500


@task_bp.route("/api/task/archived/<task_id>/resume", methods=["POST"])
def resume_archived_task(task_id: str):
    """Resume (requeue) an archived task back to adhoc.

    Premium tasks cannot be resumed and remain archived.

    Returns:
        200: Task resumed successfully (or skipped if premium).
        404: Task not found in archived queue.
        500: Internal server error.
    """
    try:
        result = resume_task(task_id)
        return jsonify(result), 200
    except TaskNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except TaskServiceError as e:
        return jsonify({"error": str(e)}), 500


@task_bp.route("/feature-forge/items/<item_id>/pause", methods=["POST"])
def pause_item_route(item_id: str):
    """Pause a checklist item by setting status to 'paused'.

    Query params:
        reason (required): Reason for pausing the item.
        slug (required): Feature slug containing the item.

    Returns:
        200: Item paused successfully with updated info.
        400: Missing or invalid reason or slug parameter.
        404: Item not found.
        500: Internal server error.
    """
    reason = request.args.get("reason", "").strip()
    if not reason:
        return jsonify({"error": "reason query parameter is required"}), 400

    slug = request.args.get("slug", "").strip()
    if not slug:
        return jsonify({"error": "slug query parameter is required"}), 400

    try:
        result = pause_item(item_id, reason, slug)
        return jsonify(result), 200
    except ItemNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except TaskServiceError as e:
        return jsonify({"error": str(e)}), 500


@task_bp.route("/feature-forge/items/<item_id>/resume", methods=["POST"])
def resume_item_route(item_id: str):
    """Resume a paused checklist item by clearing status.

    Query params:
        slug (required): Feature slug containing the item.

    Returns:
        200: Item resumed successfully (or skipped if not paused).
        400: Missing slug parameter.
        404: Item not found.
        500: Internal server error.
    """
    slug = request.args.get("slug", "").strip()
    if not slug:
        return jsonify({"error": "slug query parameter is required"}), 400

    try:
        result = resume_item(item_id, slug)
        return jsonify(result), 200
    except ItemNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except TaskServiceError as e:
        return jsonify({"error": str(e)}), 500
