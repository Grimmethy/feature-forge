"""Tests for task and item pause/resume functionality."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add paths for imports
_repo_root = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_repo_root / "server"))
sys.path.insert(0, str(_repo_root / "feature-forge" / "feature-forge-backend" / "src"))

from services.task_service import (
    pause_task,
    resume_task,
    pause_item,
    resume_item,
    TaskNotFoundError,
    ItemNotFoundError,
    TaskServiceError,
)


class TestPauseResumeService(unittest.TestCase):
    """Test the pause/resume service functions."""

    def setUp(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()
        self.pipeline_dir = Path(self.test_dir) / "pipeline"
        self.pipeline_dir.mkdir()
        (self.pipeline_dir / "queue" / "adhoc").mkdir(parents=True)
        (self.pipeline_dir / "queue" / "archived").mkdir(parents=True)

    def test_pause_task_archives_task(self):
        """Test that pausing a task moves it to archived queue."""
        # Create a test task
        task = {"id": "test-1", "state": "adhoc", "meta": {}}
        (self.pipeline_dir / "queue" / "adhoc" / "test-1.json").write_text(
            json.dumps(task), encoding="utf-8"
        )

        # Pause the task
        result = pause_task("test-1", "Testing pause", str(self.pipeline_dir))

        # Verify result
        self.assertEqual(result["id"], "test-1")
        self.assertEqual(result["state"], "archived")
        self.assertEqual(result["reason"], "Testing pause")
        self.assertIn("paused_at", result)

        # Verify task moved to archived
        archived_task = json.loads(
            (self.pipeline_dir / "queue" / "archived" / "test-1.json").read_text()
        )
        self.assertEqual(archived_task["state"], "archived")
        self.assertEqual(archived_task["meta"]["paused"], "true")

        # Verify task removed from adhoc
        self.assertFalse(
            (self.pipeline_dir / "queue" / "adhoc" / "test-1.json").exists()
        )

    def test_resume_task_requeues_to_adhoc(self):
        """Test that resuming a task moves it back to adhoc queue."""
        # Create an archived task
        task = {
            "id": "test-2",
            "state": "archived",
            "meta": {"paused": "true", "pause_reason": "Test", "paused_at": "2024-01-01"},
        }
        (self.pipeline_dir / "queue" / "archived" / "test-2.json").write_text(
            json.dumps(task), encoding="utf-8"
        )

        # Resume the task
        result = resume_task("test-2", str(self.pipeline_dir))

        # Verify result
        self.assertEqual(result["id"], "test-2")
        self.assertEqual(result["state"], "adhoc")
        self.assertIn("message", result)

        # Verify task moved to adhoc
        adhoc_task = json.loads(
            (self.pipeline_dir / "queue" / "adhoc" / "test-2.json").read_text()
        )
        self.assertEqual(adhoc_task["state"], "adhoc")
        self.assertEqual(adhoc_task["meta"]["paused"], "false")

        # Verify task removed from archived
        self.assertFalse(
            (self.pipeline_dir / "queue" / "archived" / "test-2.json").exists()
        )

    def test_resume_premium_task_keeps_archived(self):
        """Test that premium tasks cannot be resumed."""
        # Create an archived premium task
        task = {
            "id": "test-3",
            "state": "archived",
            "meta": {"premium": "true", "paused": "true"},
        }
        (self.pipeline_dir / "queue" / "archived" / "test-3.json").write_text(
            json.dumps(task), encoding="utf-8"
        )

        # Try to resume (should be no-op)
        result = resume_task("test-3", str(self.pipeline_dir))

        # Verify result indicates skip
        self.assertEqual(result["id"], "test-3")
        self.assertEqual(result["state"], "archived")
        self.assertTrue(result["premium"])
        self.assertIn("message", result)
        self.assertIn("Premium", result["message"])

        # Verify task still in archived
        self.assertTrue(
            (self.pipeline_dir / "queue" / "archived" / "test-3.json").exists()
        )

    def test_pause_task_missing_reason_raises(self):
        """Test that pausing without reason raises error."""
        with self.assertRaises(TaskServiceError) as ctx:
            pause_task("test-4", "", str(self.pipeline_dir))
        self.assertIn("reason", str(ctx.exception).lower())

    def test_pause_task_not_found_raises(self):
        """Test that pausing non-existent task raises error."""
        with self.assertRaises(TaskNotFoundError):
            pause_task("nonexistent", "Test", str(self.pipeline_dir))

    def test_resume_task_not_found_raises(self):
        """Test that resuming non-existent task raises error."""
        with self.assertRaises(TaskNotFoundError):
            resume_task("nonexistent", str(self.pipeline_dir))

    def test_pause_item_sets_status(self):
        """Test that pausing an item sets status to paused."""
        # Create a test feature with checklist
        feature_dir = Path(self.test_dir) / "features" / "test-feature"
        feature_dir.mkdir(parents=True)
        checklist = "- [ ] FF-1 Test Item\n"
        (feature_dir / "checklist.md").write_text(checklist, encoding="utf-8")

        # Pause the item
        result = pause_item("FF-1", "Testing pause", "test-feature", feature_dir.parent)

        # Verify result
        self.assertEqual(result["id"], "FF-1")
        self.assertEqual(result["status"], "paused")
        self.assertEqual(result["reason"], "Testing pause")

    def test_resume_item_clears_status(self):
        """Test that resuming an item clears paused status."""
        # Create a test feature with paused item
        feature_dir = Path(self.test_dir) / "features" / "test-feature"
        feature_dir.mkdir(parents=True)
        checklist = '- [ ] FF-2 Test Item <!-- status: paused, pause_reason: Test, paused_at: 2024-01-01 -->\n'
        (feature_dir / "checklist.md").write_text(checklist, encoding="utf-8")

        # Resume the item
        result = resume_item("FF-2", "test-feature", feature_dir.parent)

        # Verify result
        self.assertEqual(result["id"], "FF-2")
        self.assertEqual(result["status"], "active")
        self.assertIn("message", result)


if __name__ == "__main__":
    unittest.main()
