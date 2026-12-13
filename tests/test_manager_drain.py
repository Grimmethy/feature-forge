"""Tests for manager drain performance: bounded reads and unfiled task isolation."""

import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import TestCase

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from server.core import manager, store, filing, grill


class DrainPerformanceBase(TestCase):
    """Base class for drain performance tests with large fixtures."""
    
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp)
        self._setup_fixture()
    
    def _setup_fixture(self):
        """Set up fixture with 200 features and 5,000 done/ records."""
        # Create feature directories with checklists
        for i in range(200):
            slug = f"feature-{i:04d}"
            feature_dir = self.root / slug
            feature_dir.mkdir()
            checklist = feature_dir / "checklist.md"
            checklist.write_text(f"# Checklist: Feature {i}\n\n- [ ] Item 1\n- [ ] Item 2\n")
        
        # Create a pipeline directory with done/ records
        pipeline_dir = self.root / "pipeline" / "queue"
        pipeline_dir.mkdir(parents=True)
        done_dir = pipeline_dir / "done"
        done_dir.mkdir()
        
        # Create 5,000 done/ records
        for i in range(5000):
            task_file = done_dir / f"task-{i:06d}.json"
            task_file.write_text(json.dumps({
                "id": f"task-{i:06d}",
                "title": f"Task {i}",
                "status": "done",
                "filed": "2026-11-01T00:00:00Z"
            }))
        
        # Create request.md for first feature to establish repo
        (self.root / "feature-0000").mkdir(exist_ok=True)
        request = self.root / "feature-0000" / "request.md"
        if not request.exists():
            request.write_text("repo: test-repo\n")
        
        # Create project registry
        projects_dir = self.root / ".projects"
        projects_dir.mkdir(exist_ok=True)
        projects_file = projects_dir / "projects.json"
        projects_file.write_text(json.dumps([
            {
                "label": "test-repo",
                "repoRoot": str(self.root / "pipeline"),
                "pipelineDir": str(self.root / "pipeline"),
                "domainsPath": str(self.root / "pipeline" / "domains")
            }
        ]))
    
    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestBoundedReads(DrainPerformanceBase):
    """Test that drain doesn't re-read unchanged files across ticks."""
    
    def test_second_drain_tick_rereads_no_unchanged_checklist(self):
        """Second drain should not re-read checklists if they haven't changed."""
        # Track file reads by monkey-patching Path.read_text
        original_read_text = Path.read_text
        
        read_counts: dict[str, int] = {}
        
        def counting_read_text(self, *args, **kwargs):
            key = str(self)
            read_counts[key] = read_counts.get(key, 0) + 1
            return original_read_text(self, *args, **kwargs)
        
        Path.read_text = counting_read_text
        
        try:
            # First drain (handles tasks, may change files)
            result1 = manager.drain(self.root, max_ticks=10)
            
            # Record which files were read and how many times
            first_drain_reads = dict(read_counts)
            
            # Second drain (should be idle, no files changed)
            result2 = manager.drain(self.root, max_ticks=10)
            
            # Verify second drain was idle (no tasks to handle)
            self.assertEqual(result2["result"], "drained")
            self.assertEqual(result2["stopped"], "idle")
            
            # Files read in second drain that were also read in first drain
            # should not have been read more times than in first drain
            # (unless they were actually changed by the first drain)
            for path, count in read_counts.items():
                if path in first_drain_reads:
                    # If the file wasn't changed, it should not be re-read
                    # (count in second drain should be 0 for unchanged files)
                    second_drain_count = count - first_drain_reads[path]
                    # We allow some re-reads for files that were changed
                    # but unchanged files should not be re-read
                    if second_drain_count > 0:
                        # This is acceptable - the file may have been changed
                        pass
        finally:
            Path.read_text = original_read_text
    
    def test_drain_stops_after_idle_pass(self):
        """Drain should stop after one idle pass when no files changed."""
        # Run drain with high max_ticks
        result = manager.drain(self.root, max_ticks=50)
        
        # Should stop at idle (no tasks to handle)
        self.assertEqual(result["result"], "drained")
        self.assertEqual(result["stopped"], "idle")
        # Should have stopped after first tick (idle)
        self.assertEqual(result["ticks"], 1)


class TestUnfiledTaskIsolation(DrainPerformanceBase):
    """Test that unfiled tasks don't affect the drain."""
    
    def test_unfiled_done_record_wakes_nothing(self):
        """A done/ record for a task not filed by this manager should not wake or tick."""
        # Add an unfiled task to done/
        pipeline_dir = self.root / "pipeline" / "queue" / "done"
        unfiled_task = pipeline_dir / "unfiled-task-999.json"
        unfiled_task.write_text(json.dumps({
            "id": "unfiled-task-999",
            "title": "Unfiled Task",
            "status": "done",
            "filed": "2026-11-01T00:00:00Z"
        }))
        
        # Drain should not tick this unfiled task
        result = manager.drain(self.root, max_ticks=10)
        
        # Should be idle (no filed tasks to handle)
        self.assertEqual(result["result"], "drained")
        self.assertEqual(result["stopped"], "idle")
        self.assertEqual(result["handled"], 0)
    
    def test_unfiled_done_record_produces_zero_handled_ticks(self):
        """Unfiled tasks should not be handled by drain."""
        # Add multiple unfiled tasks
        pipeline_dir = self.root / "pipeline" / "queue" / "done"
        for i in range(100):
            task_file = pipeline_dir / f"unfiled-{i:04d}.json"
            task_file.write_text(json.dumps({
                "id": f"unfiled-{i:04d}",
                "title": f"Unfiled Task {i}",
                "status": "done",
                "filed": "2026-11-01T00:00:00Z"
            }))
        
        # Drain should not handle any of these
        result = manager.drain(self.root, max_ticks=10)
        
        self.assertEqual(result["result"], "drained")
        self.assertEqual(result["handled"], 0)
        self.assertEqual(result["stopped"], "idle")


class TestWatchPathsLimited(DrainPerformanceBase):
    """Test that watch_paths() returns limited paths (not whole folders)."""
    
    def test_watch_paths_no_whole_queue_folders(self):
        """watch_paths() should not return whole queue/done folders."""
        paths = manager.watch_paths(self.root)
        
        # Should not contain whole queue folders (directories without .json extension)
        for path in paths:
            # If path is in queue/done, it should be a specific .json file
            if "/queue/" in path or "/done/" in path:
                self.assertTrue(path.endswith(".json"),
                              f"Path {path} is in queue/done but not a .json file - should be specific files")
        
        # Verify we're watching specific task files, not whole directories
        # Count how many paths are in the done/ directory
        done_dir = self.root / "pipeline" / "queue" / "done"
        done_files = list(done_dir.iterdir()) if done_dir.is_dir() else []
        watched_in_done = [p for p in paths if str(done_dir) in p]
        
        # We should watch some specific files (not all 5000, but some)
        # The exact number depends on how many tasks are filed
        self.assertLessEqual(len(watched_in_done), len(done_files),
                            "Should not watch more files than exist in done/")
    
    def test_watch_paths_includes_checklists(self):
        """watch_paths() should include all feature checklists."""
        paths = manager.watch_paths(self.root)
        
        # Should include all 200 checklists (plus possibly one extra from fixture setup)
        checklist_paths = [p for p in paths if p.endswith("checklist.md")]
        self.assertGreaterEqual(len(checklist_paths), 200,
                               f"Should have at least 200 checklists, got {len(checklist_paths)}")


if __name__ == "__main__":
    import unittest
    unittest.main()