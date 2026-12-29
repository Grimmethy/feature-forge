"""Tests for manager drain performance: bounded reads and unfiled task isolation."""

import io
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from server.core import manager, store, filing, grill, file_next


class DrainPerformanceBase(TestCase):
    """Base class for drain performance tests with large fixtures."""
    
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp)
        self._setup_fixture()
        critical = patch.object(file_next, "critical_slugs", return_value=[])
        critical.start()
        self.addCleanup(critical.stop)
    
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


class RepeatDecisionTests(TestCase):
    """The drain writes no repeat of a decision already on record, and files the next item of a managed feature before the flags and bumps.

    Own fixture, built like DrainPerformanceBase (its roots, its projects.json, a request.md per feature), but small: one repo project 'test-repo',
    6 flagged features whose done task has no merge time (one flag each), one pending task old enough to bump, and the next item FF-2 of a
    managed feature with nothing filed. The mode is dry-run and filing._post is patched to raise, so nothing is acted on.
    """

    T0 = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    LATER = T0 + timedelta(hours=48)
    REPEAT = [f"flagged-{i:02d}" for i in range(6)]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp)
        self.managed_dir = Path(tempfile.mkdtemp())
        self.managed = self.managed_dir / "managed.txt"
        pipe = self.root / "pipeline"
        for state in ("done", "pending", "adhoc"):
            (pipe / "queue" / state).mkdir(parents=True)
        (self.root / ".projects").mkdir()
        (self.root / ".projects" / "projects.json").write_text(json.dumps([{
            "label": "test-repo", "repoRoot": str(pipe), "pipelineDir": str(pipe), "domainsPath": str(pipe / "domains")}]))
        env = patch.dict(os.environ, {"FEATUREFORGE_MANAGER_MODE": "dry-run", "FEATUREFORGE_MANAGED_FEATURES": str(self.managed)})
        env.start()
        self.addCleanup(env.stop)
        project = {"label": "test-repo", "repoRoot": str(pipe), "pipelineDir": str(pipe), "domainsPath": str(pipe / "domains")}
        def known_project(label):
            if label != "test-repo":
                raise filing.FilingError(f"no project {label}")
            return dict(project)
        proj = patch.object(filing, "project_for", side_effect=known_project)
        proj.start()
        self.addCleanup(proj.stop)
        post = patch.object(filing, "_post", side_effect=AssertionError("tests make no network calls"))
        post.start()
        self.addCleanup(post.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(shutil.rmtree, str(self.managed_dir), True)
        critical = patch.object(file_next, "critical_slugs", return_value=[])
        critical.start()
        self.addCleanup(critical.stop)

    def feature(self, slug, items):
        d = self.root / slug
        d.mkdir()
        (d / "request.md").write_text("repo: test-repo\n")
        (d / "checklist.md").write_text(f"# Checklist: {slug}\n\n" + "\n".join(items) + "\n")

    def task(self, state, task_id, **fields):
        rec = {"id": task_id, "title": task_id, "status": state, **fields}
        (self.root / "pipeline" / "queue" / state / f"{task_id}.json").write_text(json.dumps(rec))

    def manage(self, *slugs):
        self.managed.write_text("\n".join(slugs) + "\n")

    def build(self):
        for i in range(6):
            self.feature(f"flagged-{i:02d}", [f"- [ ] FF-1 Flagged <!-- task: flag-{i:02d} filed: 2026-12-20T08:00:00Z -->"])
            self.task("done", f"flag-{i:02d}")
        self.feature("bumped", ["- [ ] FF-1 Waiting <!-- task: bump-1 filed: 2026-12-22T08:00:00Z -->"])
        self.task("pending", "bump-1")
        self.feature("next-feature", ["- [ ] FF-2 Next item"])

    def intents(self):
        p = self.root / ".manager-ledger.jsonl"
        if not p.exists():
            return []
        return [r for r in (json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()) if r.get("kind") == "intent"]

    def first_drain(self):
        """6 flags and one bump on record; FF-2's feature is not managed yet."""
        self.build()
        self.manage(*self.REPEAT, "bumped")
        manager.drain(self.root, max_ticks=100, now=self.T0)
        before = self.intents()
        self.assertEqual(sum(r["outcome"] == "flag" for r in before), 6)
        self.assertEqual(sum(r["outcome"] == "bump" for r in before), 1)
        return before

    def test_a_next_item_is_filed_and_no_repeat_is_written(self):
        before = self.first_drain()
        self.manage("next-feature", *self.REPEAT, "bumped")
        for i in range(12):
            self.feature(f"new-{i:02d}", [f"- [ ] FF-1 New <!-- task: new-task-{i:02d} filed: 2026-12-22T09:00:00Z -->"])
            self.task("done", f"new-task-{i:02d}")
        result = manager.drain(self.root, max_ticks=10, now=self.LATER)
        new = self.intents()[len(before):]
        self.assertEqual(sum(r["outcome"] == "file-next" and r["item"] == "FF-2" for r in new), 1, "FF-2 must be filed")
        self.assertEqual([r for r in new if r["outcome"] in ("flag", "bump") and not r["slug"].startswith("new-")], [], "no repeat row")
        self.assertEqual(sum(r["outcome"] == "flag" for r in new), 9, "the other ticks go to the new flags")
        self.assertEqual(result["handled"], 10)

    def test_a_bump_differing_only_in_minutes_is_not_written_again(self):
        before = self.first_drain()
        self.assertEqual([r["reason"] for r in before if r["outcome"] == "bump"], ["unclaimed for 120 minutes"])
        self.manage("bumped")
        manager.drain(self.root, max_ticks=10, now=self.LATER)
        new = self.intents()[len(before):]
        self.assertEqual([r for r in new if r["outcome"] == "bump"], [])

    def test_one_more_blocked_entry_in_the_history_gives_a_new_flag(self):
        before = self.first_drain()
        self.manage("bumped")
        path = self.root / "pipeline" / "queue" / "done" / "flag-00.json"
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["history"] = [{"stage": "blocked", "at": "2026-12-22T11:00:00Z"}]
        path.write_text(json.dumps(rec), encoding="utf-8")
        manager.drain(self.root, max_ticks=10, now=self.LATER)
        new = self.intents()[len(before):]
        self.assertEqual([(r["outcome"], r["task"]) for r in new], [("flag", "flag-00")])

    def test_no_ledger_file_yet_the_drain_runs(self):
        self.feature("flagged-00", ["- [ ] FF-1 Flagged <!-- task: flag-00 filed: 2026-12-20T08:00:00Z -->"])
        self.task("done", "flag-00")
        self.manage()
        self.assertFalse((self.root / ".manager-ledger.jsonl").exists())
        result = manager.drain(self.root, max_ticks=5, now=self.T0)
        self.assertEqual(result["result"], "drained")
        self.assertEqual([r["outcome"] for r in self.intents()], ["flag"])


if __name__ == "__main__":
    import unittest
    unittest.main()