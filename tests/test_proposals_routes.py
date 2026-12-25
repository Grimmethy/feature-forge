"""Tests for the proposals routes through Flask's test client. HOME points at a temp directory so the routes
read and write their proposals folder there (they expand ~/.local/state/pipeline-ops/reposcout/proposals),
never the live one. Plain unittest; skipped where flask or markdown is not installed."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from server import app as appmod
except ImportError:
    appmod = None


@unittest.skipIf(appmod is None, "flask and markdown are not installed")
class ProposalRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = Path(tmp.name)
        self.pdir = t / ".local" / "state" / "pipeline-ops" / "reposcout" / "proposals"
        self.pdir.mkdir(parents=True)
        saved = os.environ.get("HOME")

        def restore():
            if saved is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = saved
        self.addCleanup(restore)
        os.environ["HOME"] = str(t)
        app = appmod.create_app(t / "features")
        app.config["TESTING"] = True
        self.client = app.test_client()

    def write_scout(self, repo, proposals):
        (self.pdir / f"{repo}.json").write_text(json.dumps({"repo": repo, "value": 1, "proposals": proposals}))

    def proposal(self, pid, title="Adopt the thing", why="It saves time"):
        return {"id": pid, "title": title, "why": why}

    def test_list_returns_200_and_lists_a_json_proposal(self):
        self.write_scout("alpha", [self.proposal("42")])
        r = self.client.get("/api/proposals")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([d["repo"] for d in r.get_json()], ["alpha"])

    def test_dismiss_returns_200_and_records_a_timestamp(self):
        self.write_scout("alpha", [self.proposal("42")])
        r = self.client.post("/api/proposals/alpha/42/dismiss", json={"why": "It saves time"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("key", r.get_json())
        records = [json.loads(line) for line in (self.pdir / "dismissals.jsonl").read_text().splitlines() if line.strip()]
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0]["repo"], records[0]["id"]), ("alpha", "42"))
        self.assertTrue(records[0]["dismissedAt"])

    def test_dismiss_is_keyed_on_repo_and_id(self):
        self.write_scout("alpha", [self.proposal("42")])
        self.write_scout("beta", [self.proposal("42")])
        r = self.client.post("/api/proposals/alpha/42/dismiss", json={"why": "It saves time"})
        self.assertEqual(r.status_code, 200)
        listed = {d["repo"]: d for d in self.client.get("/api/proposals").get_json()}
        self.assertEqual(set(listed), {"alpha", "beta"})
        self.assertTrue(listed["alpha"]["proposals"][0]["dismissed"])
        self.assertFalse(listed["beta"]["proposals"][0]["dismissed"])


if __name__ == "__main__":
    unittest.main()
