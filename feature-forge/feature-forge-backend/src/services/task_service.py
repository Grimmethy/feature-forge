"""Task and item pause/resume service.

Handles pausing and resuming of tasks and items in the Feature Forge system.
Tasks are managed through the Agent Manager pipeline, while items are
checklist items stored in feature files.

Premium tasks cannot be resumed (kept archived permanently).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.core import store
from server.core import filing


class TaskServiceError(Exception):
    """Base exception for task service operations."""
    pass


class TaskNotFoundError(TaskServiceError):
    """Task not found in the pipeline."""
    pass


class ItemNotFoundError(TaskServiceError):
    """Item not found in the feature checklist."""
    pass


def _now_iso() -> str:
    """Return current UTC time as ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


def _pipeline_path(project: str | None = None) -> Path:
    """Get the pipeline directory path for a project.

    Args:
        project: Project label or repo root. If None, uses default.

    Returns:
        Path to the pipeline directory.
    """
    if project:
        # Try to find project in registry
        try:
            proj = filing.project_for(project)
            return Path(proj["pipelineDir"])
        except filing.NotRegisteredError:
            # If not registered, treat as direct path
            return Path(project)
    else:
        # Use default AM core
        return filing.AM_CORE


def pause_task(task_id: str, reason: str, project: str | None = None) -> dict[str, Any]:
    """Pause (archive) a task.

    Moves the task from its current state to the archived queue.
    Premium tasks remain archived (cannot be resumed).

    Args:
        task_id: The task identifier (e.g., 'HUB0127-a').
        reason: Reason for pausing (required).
        project: Optional project label for the pipeline.

    Returns:
        Dict with task info including id, state, and reason.

    Raises:
        TaskNotFoundError: If the task doesn't exist.
        TaskServiceError: If the pause operation fails.
    """
    if not reason:
        raise TaskServiceError("reason is required for pausing a task")

    # Find the task in the pipeline
    task_record = _find_task(task_id, project)
    if task_record is None:
        raise TaskNotFoundError(f"Task {task_id} not found")

    # Check if premium
    is_premium = task_record.get("meta", {}).get("premium") == "true"

    # Get pipeline path
    pipeline = _pipeline_path(project)

    # Archive the task
    archived_path = pipeline / "queue" / "archived"
    archived_path.mkdir(parents=True, exist_ok=True)

    # Update task record with pause info
    task_record["state"] = "archived"
    task_record["meta"] = task_record.get("meta", {})
    task_record["meta"]["paused"] = "true"
    task_record["meta"]["pause_reason"] = reason
    task_record["meta"]["paused_at"] = _now_iso()

    # Write to archived queue
    archived_file = archived_path / f"{task_id}.json"
    archived_file.write_text(json.dumps(task_record, indent=2), encoding="utf-8")

    # Remove from previous queue
    _remove_task_from_queues(task_id, project)

    return {
        "id": task_id,
        "state": "archived",
        "premium": is_premium,
        "reason": reason,
        "paused_at": task_record["meta"]["paused_at"],
    }


def resume_task(task_id: str, project: str | None = None) -> dict[str, Any]:
    """Resume (requeue) an archived task.

    Moves the task from archived back to adhoc queue.
    Premium tasks cannot be resumed (remain archived).

    Args:
        task_id: The task identifier.
        project: Optional project label for the pipeline.

    Returns:
        Dict with task info including id, state, and message.

    Raises:
        TaskNotFoundError: If the task doesn't exist or isn't archived.
        TaskServiceError: If the resume operation fails.
    """
    # Get pipeline path
    pipeline = _pipeline_path(project)

    # Find the task in archived queue
    archived_file = pipeline / "queue" / "archived" / f"{task_id}.json"
    if not archived_file.exists():
        raise TaskNotFoundError(f"Task {task_id} not found in archived queue")

    try:
        task_record = json.loads(archived_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        raise TaskServiceError(f"Failed to read task {task_id}: {e}")

    # Check if premium - cannot resume premium tasks
    is_premium = task_record.get("meta", {}).get("premium") == "true"
    if is_premium:
        return {
            "id": task_id,
            "state": "archived",
            "premium": True,
            "message": "Premium task cannot be resumed, remains archived",
        }

    # Requeue to adhoc
    adhoc_path = pipeline / "queue" / "adhoc"
    adhoc_path.mkdir(parents=True, exist_ok=True)

    # Update task record
    task_record["state"] = "adhoc"
    task_record["meta"] = task_record.get("meta", {})
    task_record["meta"]["paused"] = "false"
    if "pause_reason" in task_record["meta"]:
        del task_record["meta"]["pause_reason"]
    if "paused_at" in task_record["meta"]:
        del task_record["meta"]["paused_at"]
    task_record["meta"]["resumed_at"] = _now_iso()

    # Write to adhoc queue
    adhoc_file = adhoc_path / f"{task_id}.json"
    adhoc_file.write_text(json.dumps(task_record, indent=2), encoding="utf-8")

    # Remove from archived queue
    if archived_file.exists():
        archived_file.unlink()

    return {
        "id": task_id,
        "state": "adhoc",
        "premium": False,
        "message": "Task requeued to adhoc",
    }


def pause_item(item_id: str, reason: str, slug: str, root: Path | None = None) -> dict[str, Any]:
    """Pause a checklist item by setting status to 'paused'.

    Args:
        item_id: The item identifier (e.g., 'FF-3').
        reason: Reason for pausing (required).
        slug: Feature slug containing the item.
        root: Optional feature root directory.

    Returns:
        Dict with item info including id, status, and reason.

    Raises:
        ItemNotFoundError: If the item doesn't exist.
        TaskServiceError: If the pause operation fails.
    """
    if not reason:
        raise TaskServiceError("reason is required for pausing an item")

    # Parse the checklist to find the item
    checklist_text = store.read_file(slug, "checklist.md", root)
    entries = filing.checklist.parse(checklist_text)
    item = None
    for it in filing.checklist.items(entries):
        if it["id"] == item_id:
            item = it
            break

    if item is None:
        raise ItemNotFoundError(f"Item {item_id} not found in feature {slug}")

    # Update item with pause info
    item["status"] = "paused"
    item["meta"] = item.get("meta", {})
    item["meta"]["pause_reason"] = reason
    item["meta"]["paused_at"] = _now_iso()

    # Write back to checklist
    _update_item_in_checklist(slug, item_id, item, entries, root)

    return {
        "id": item_id,
        "status": "paused",
        "reason": reason,
        "paused_at": item["meta"]["paused_at"],
    }


def resume_item(item_id: str, slug: str, root: Path | None = None) -> dict[str, Any]:
    """Resume a paused checklist item by clearing status.

    Args:
        item_id: The item identifier.
        slug: Feature slug containing the item.
        root: Optional feature root directory.

    Returns:
        Dict with item info including id and status.

    Raises:
        ItemNotFoundError: If the item doesn't exist or isn't paused.
        TaskServiceError: If the resume operation fails.
    """
    # Parse the checklist to find the item
    checklist_text = store.read_file(slug, "checklist.md", root)
    entries = filing.checklist.parse(checklist_text)
    item = None
    for it in filing.checklist.items(entries):
        if it["id"] == item_id:
            item = it
            break

    if item is None:
        raise ItemNotFoundError(f"Item {item_id} not found in feature {slug}")

    # Check if paused
    if item.get("status") != "paused":
        return {
            "id": item_id,
            "status": item.get("status", "active"),
            "message": "Item is not paused",
        }

    # Clear pause info
    item["status"] = "active"
    item["meta"] = item.get("meta", {})
    if "pause_reason" in item["meta"]:
        del item["meta"]["pause_reason"]
    if "paused_at" in item["meta"]:
        del item["meta"]["paused_at"]
    item["meta"]["resumed_at"] = _now_iso()

    # Write back to checklist
    _update_item_in_checklist(slug, item_id, item, entries, root)

    return {
        "id": item_id,
        "status": "active",
        "message": "Item resumed",
    }


def _find_task(task_id: str, project: str | None = None) -> dict[str, Any] | None:
    """Find a task by ID across all pipeline queues.

    Args:
        task_id: The task identifier.
        project: Optional project label.

    Returns:
        Task record if found, else None.
    """
    pipeline = _pipeline_path(project)
    queue_base = pipeline / "queue"

    for state in ["adhoc", "pending", "review", "blocked", "done", "archived",
                   "needs-clarification", "awaiting-confirm", "coordinating"]:
        task_file = queue_base / state / f"{task_id}.json"
        if task_file.exists():
            try:
                return json.loads(task_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
    return None


def _remove_task_from_queues(task_id: str, project: str | None = None) -> None:
    """Remove a task file from all pipeline queues.

    Args:
        task_id: The task identifier.
        project: Optional project label.
    """
    pipeline = _pipeline_path(project)
    queue_base = pipeline / "queue"

    for state in ["adhoc", "pending", "review", "blocked", "done", "archived",
                   "needs-clarification", "awaiting-confirm", "coordinating"]:
        task_file = queue_base / state / f"{task_id}.json"
        if task_file.exists():
            task_file.unlink()


def _update_item_in_checklist(slug: str, item_id: str, item: dict, entries: list, root: Path | None = None) -> None:
    """Update an item in the checklist file.

    Args:
        slug: Feature slug.
        item_id: Item identifier.
        item: Updated item dict.
        entries: Parsed checklist entries.
        root: Optional feature root.
    """
    # Reconstruct checklist text
    checklist_text = filing.checklist.format(entries)

    # Write updated checklist
    store.write_file(slug, "checklist.md", checklist_text, root)


# Re-export for convenience
__all__ = [
    "pause_task",
    "resume_task",
    "pause_item",
    "resume_item",
    "TaskServiceError",
    "TaskNotFoundError",
    "ItemNotFoundError",
]
