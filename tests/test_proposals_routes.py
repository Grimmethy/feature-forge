"""Tests for the proposals routes through Flask's test client. HOME points at a temp directory so the routes
read and write their proposals folder there (they expand ~/.local/state/pipeline-ops/reposcout/proposals),
never the live one. Plain unittest; skipped where flask or markdown is not installed."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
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

    def ledger(self):
        path = self.pdir / "dismissals.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def test_each_dismissal_appends_a_record(self):
        self.write_scout("alpha", [self.proposal("1"), self.proposal("2", title="Second thing")])
        self.assertEqual(self.client.post("/api/proposals/alpha/1/dismiss", json={"why": "It saves time"}).status_code, 200)
        self.assertEqual(self.client.post("/api/proposals/alpha/2/dismiss", json={"why": "It saves time"}).status_code, 200)
        self.assertEqual([r["id"] for r in self.ledger()], ["1", "2"])

    def test_dismissed_at_is_a_recent_iso_timestamp(self):
        self.write_scout("alpha", [self.proposal("42")])
        self.client.post("/api/proposals/alpha/42/dismiss", json={"why": "It saves time"})
        stamp = datetime.fromisoformat(self.ledger()[-1]["dismissedAt"])
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        age = abs((datetime.now(timezone.utc) - stamp).total_seconds())
        self.assertLess(age, 300)

    def test_list_responds_with_json_content_type(self):
        self.write_scout("alpha", [self.proposal("42")])
        r = self.client.get("/api/proposals")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/json")

    def test_dismiss_unknown_id_returns_404_and_appends_nothing(self):
        self.write_scout("alpha", [self.proposal("42")])
        r = self.client.post("/api/proposals/alpha/999/dismiss", json={"why": "It saves time"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.ledger(), [])

    def test_dismiss_empty_why_returns_400_and_appends_nothing(self):
        self.write_scout("alpha", [self.proposal("42")])
        r = self.client.post("/api/proposals/alpha/42/dismiss", json={"why": ""})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.ledger(), [])


if __name__ == "__main__":
    unittest.main()
