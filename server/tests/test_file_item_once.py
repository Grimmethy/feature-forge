'''One File at a time per checklist item: two overlapping File calls leave one queued task record (friction 2675).'''
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from server.core import filing, store


class FileItemOnceTests(unittest.TestCase):
    def test_two_overlapping_files_queue_one_task(self):
        saved_runner, saved_proj = filing.runner, os.environ.get("FEATUREFORGE_PROJECTS")
        self.addCleanup(setattr, filing, "runner", saved_runner)
        self.addCleanup(lambda: os.environ.pop("FEATUREFORGE_PROJECTS", None) if saved_proj is None else os.environ.__setitem__("FEATUREFORGE_PROJECTS", saved_proj))
        calls = []

        def slow_runner(cmd, **kw):
            calls.append(cmd)
            time.sleep(0.4)                       # the second File call arrives while the first is still queueing
            return subprocess.CompletedProcess(cmd, 0, stdout=f"queued adhoc task: /p/queue/adhoc/task-{len(calls)}.json\n", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "features"
            reg = Path(tmp) / "projects.json"
            reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/d.json", "label": "alpha"}]))
            os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
            slug = store.create_feature("Thing", "build a thing\nrepo: alpha", root)
            store.write_file(slug, "checklist.md", "# Checklist: Thing\n\n- [ ] FF-1 Build the core\n  Write core.py with tests.\n", root)
            filing.runner = slow_runner
            results = []

            def go():
                try:
                    results.append(("ok", filing.file_item(slug, "FF-1", False, root)))
                except filing.FilingError as e:
                    results.append(("err", str(e)))

            ts = [threading.Thread(target=go) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(sorted(r[0] for r in results), ["err", "ok"])
        self.assertIn("already filed", [r[1] for r in results if r[0] == "err"][0])


if __name__ == "__main__":
    unittest.main()
