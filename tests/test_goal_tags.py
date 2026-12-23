"""Tests for GET/POST /api/features/<slug>/goals (server/core/goal_tags.py). Plain unittest; skipped where flask or
markdown is not installed. Each test gets its own temp features folder and its own ceo skill page through the
FEATUREFORGE_CEO_SKILL setting, so no test reads the real ~/.claude."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
try:
    from server.app import create_app
    from server.core import filing, goal_tags, store
except ImportError:
    create_app = None
    store = filing = goal_tags = None

SKILL = "# CEO\n\n## Goals\n\n**G-1 Ship** something.\n\n**G-2 Grow** something.\n\n**G-4 Keep** something.\n"


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class GoalTagRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        self.skill = Path(tmp.name) / "SKILL.md"
        self.skill.write_text(SKILL, encoding="utf-8")
        env = mock.patch.dict(os.environ, {"FEATUREFORGE_CEO_SKILL": str(self.skill)})
        env.start()
        self.addCleanup(env.stop)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: (_ for _ in ()).throw(OSError("no dashboard in tests"))
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        self.client = create_app(self.root).test_client()
        self.slug = store.create_feature("Alpha", "Some body text.", self.root)
        self.req = self.root / self.slug / "request.md"

    def post(self, tags, by, slug=None):
        return self.client.post(f"/api/features/{slug or self.slug}/goals", json={"tags": tags, "by": by})

    def test_get_without_line_is_empty(self):
        r = self.client.get(f"/api/features/{self.slug}/goals")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json(), {"tags": [], "by": None})

    def test_round_trip(self):
        r = self.post(["G-2", "G-4"], "proposed")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json(), {"tags": ["G-2", "G-4"], "by": "proposed"})
        lines = self.req.read_text(encoding="utf-8").split("\n")
        self.assertEqual(lines[0], "# Alpha")
        self.assertEqual(lines[1], "goals: G-2, G-4 (proposed)")
        self.assertEqual(self.client.get(f"/api/features/{self.slug}/goals").get_json(),
                         {"tags": ["G-2", "G-4"], "by": "proposed"})
        self.assertTrue(list((self.root / self.slug / ".history").glob("request.md.*")), "no .history copy")

    def test_replace(self):
        self.post(["G-2", "G-4"], "proposed")
        r = self.post(["G-1"], "owner")
        self.assertEqual(r.status_code, 200, r.get_json())
        text = self.req.read_text(encoding="utf-8")
        goal_lines = [l for l in text.split("\n") if l.startswith("goals:")]
        self.assertEqual(goal_lines, ["goals: G-1"])
        self.assertEqual(self.client.get(f"/api/features/{self.slug}/goals").get_json(), {"tags": ["G-1"], "by": "owner"})

    def test_rest_of_file_unchanged_crlf(self):
        before = b"# Alpha\r\ntags: a, b\r\n\r\nBody line one.\r\n\r\n## Notes\r\ngoals: not a header\r\nlast line no newline"
        self.req.write_bytes(before)
        self.assertEqual(self.post(["G-2"], "proposed").status_code, 200)
        after = self.req.read_bytes()
        self.assertEqual(after.replace(b"goals: G-2 (proposed)\r\n", b"", 1), before)
        self.assertTrue(after.startswith(b"# Alpha\r\ngoals: G-2 (proposed)\r\n"))
        # Replacing keeps every other byte too.
        self.assertEqual(self.post(["G-1", "G-4"], "owner").status_code, 200)
        self.assertEqual(self.req.read_bytes(), before.replace(b"# Alpha\r\n", b"# Alpha\r\ngoals: G-1, G-4\r\n", 1))
        self.assertTrue(list((self.root / self.slug / ".history").glob("request.md.*")))

    def test_owner_tags_kept_against_proposed(self):
        self.assertEqual(self.post(["G-1"], "owner").status_code, 200)
        before = self.req.read_bytes()
        r = self.post(["G-2"], "proposed")
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertIn("owner", r.get_json()["error"])
        self.assertEqual(self.req.read_bytes(), before)

    def test_unknown_id_refused(self):
        before = self.req.read_bytes()
        r = self.post(["G-2", "G-9"], "owner")
        self.assertEqual(r.status_code, 400, r.get_json())
        self.assertIn("G-9", r.get_json()["error"])
        self.assertEqual(self.req.read_bytes(), before)

    def test_page_read_on_each_call(self):
        self.assertEqual(self.post(["G-7"], "owner").status_code, 400)
        self.skill.write_text(SKILL + "\n**G-7 New** goal.\n", encoding="utf-8")
        self.assertEqual(self.post(["G-7"], "owner").status_code, 200)

    def test_unreadable_page_refused(self):
        self.skill.unlink()
        before = self.req.read_bytes()
        r = self.post(["G-2"], "owner")
        self.assertEqual(r.status_code, 400, r.get_json())
        self.assertIn("cannot read", r.get_json()["error"])
        self.assertEqual(self.req.read_bytes(), before)

    def test_bad_body_refused(self):
        self.assertEqual(self.post(["G-2"], "someone").status_code, 400)
        self.assertEqual(self.post("G-2", "owner").status_code, 400)

    def test_unknown_slug_404(self):
        self.assertEqual(self.client.get("/api/features/no-such/goals").status_code, 404)
        self.assertEqual(self.post(["G-2"], "owner", slug="no-such").status_code, 404)

    def test_seed_instruction(self):
        self.assertIn("ceo skill", goal_tags.seed_instruction())
        self.assertIn("G-2", goal_tags.seed_instruction())
        self.skill.unlink()
        self.assertIn("No goal tags proposed", goal_tags.seed_instruction())

    def test_grill_seed_has_instruction(self):
        from server.core import grill
        empty = {"source": "t", "principles": [], "file": "", "text": "", "error": "none"}
        repos = self.root.parent / "repos"
        repos.mkdir()
        text, _ = grill.build_seed(self.slug, self.root, repos, principles=empty)
        self.assertIn("Goal tags: propose goal tags", text)
        self.skill.unlink()
        text, _ = grill.build_seed(self.slug, self.root, repos, principles=empty)
        self.assertIn("No goal tags proposed", text)

    def test_invalid_line_is_no_tags_one_finding(self):
        self.req.write_text("# Alpha\ngoals: banana, G-2\n\nBody.\n", encoding="utf-8")
        goal_tags._logged.clear()
        with self.assertLogs(goal_tags.log, level="WARNING") as cm:
            for _ in range(3):
                r = self.client.get(f"/api/features/{self.slug}/goals")
                self.assertEqual(r.get_json(), {"tags": [], "by": None})
        self.assertEqual(len(cm.records), 1)

    def test_list_rows_carry_tags_and_page_chips_wrap(self):
        self.post(["G-2"], "proposed")
        rows = self.client.get("/api/features").get_json()
        row = next(r for r in rows if r["slug"] == self.slug)
        self.assertEqual((row["goals"], row["goalsBy"]), (["G-2"], "proposed"))
        page = (repo_root / "web" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(page, r"\.goals\{[^}]*flex-wrap:wrap")
        self.assertIn("gchip ${p?'proposed':'owner'}", page)

    def test_goal_tag_ids_route(self):
        self.assertEqual(self.client.get("/api/goal-tags").get_json(), {"ids": ["G-1", "G-2", "G-4"]})


if __name__ == "__main__":
    unittest.main()
