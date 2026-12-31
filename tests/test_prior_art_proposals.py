"""The Proposals page's main list (design D12): every use/adapt result in every features/*/prior-art.md, with its feature, its Grill
adopt question, the waiting flag (features/<slug>/adopt-pending) and the recorded answer. Temp features folders only."""
import sys
import tempfile
import unittest
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))

from server.core import adopt_cases, adopt_pending, prior_art_proposals  # noqa: E402

try:
    from server.app import create_app
except ImportError:
    create_app = None

ROWS = {
    "alpha": "\n".join([
        "searched: 2026-12-06 status: done", "queries:", "- github-repos: a", "rows:",
        "- a/one https://github.com/a/one | label: use | license: MIT | stars: 10 | last commit: 2026-11-01 | reason: does it",
        "- a/two https://github.com/a/two | label: learn | license: MIT | stars: 1 | last commit: unknown | reason: ideas only", ""]),
    "beta": "\n".join([
        "searched: 2026-12-05 status: done", "rows:",
        "- b/one https://github.com/b/one | label: adapt | license: Apache-2.0 | stars: unknown | last commit: unknown | reason: close", ""]),
    "gamma": "searched: 2026-12-06 status: failed\nqueries:\n- model: labelling (failed: x)\nrows:\n- g/one https://github.com/g/one | label: use | license: MIT | stars: 1 | last commit: unknown | reason: a failed search is not listed\n",
    "delta": "not a prior-art file\n",
}


def make(root: Path):
    for slug, text in ROWS.items():
        d = root / slug
        d.mkdir()
        (d / "request.md").write_text(f"# {slug.title()} feature\n", encoding="utf-8")
        (d / "prior-art.md").write_text(text, encoding="utf-8")
    (root / "empty").mkdir()
    adopt_pending.mark_pending(root / "beta", ["Adopt or build `b/one`?"])


class AdoptRowsTests(unittest.TestCase):
    def test_lists_only_use_and_adapt_with_feature_question_and_waiting(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            make(root)
            rows = prior_art_proposals.adopt_rows(root)
            self.assertEqual([(r["slug"], r["name"], r["label"]) for r in rows], [("alpha", "a/one", "use"), ("beta", "b/one", "adapt")])
            a, b = rows
            self.assertEqual((a["title"], a["question"], a["waiting"], a["answer"], a["key"]),
                             ("Alpha feature", "Adopt or build `a/one`?", False, None, "https://github.com/a/one"))
            self.assertTrue(b["waiting"])
            self.assertEqual((b["license"], b["stars"], b["searched"]), ("Apache-2.0", None, "2026-12-05"))

    def test_answered_rows_sort_after_open_ones_and_carry_the_case(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            make(root)
            adopt_cases.record_answer(root / "alpha", "https://github.com/a/one", "build", "too big")
            rows = prior_art_proposals.adopt_rows(root)
            self.assertEqual([r["slug"] for r in rows], ["beta", "alpha"])
            self.assertEqual((rows[1]["answer"]["answer"], rows[1]["answer"]["ownerReason"]), ("build", "too big"))

    def test_missing_root_is_empty(self):
        self.assertEqual(prior_art_proposals.adopt_rows(Path("/nonexistent/features-root")), [])


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class RouteTests(unittest.TestCase):
    def test_route_lists_rows_and_answers_record_through_the_feature_route(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            make(root)
            client = create_app(root).test_client()
            rows = client.get("/api/proposals/prior-art").get_json()
            self.assertEqual([r["slug"] for r in rows], ["alpha", "beta"])
            r = client.post("/api/features/beta/prior-art/answer", json={"key": "https://github.com/b/one", "answer": "adopt"})
            self.assertEqual(r.status_code, 201, r.get_json())
            rows = client.get("/api/proposals/prior-art").get_json()
            self.assertEqual([(x["slug"], (x["answer"] or {}).get("answer")) for x in rows], [("alpha", None), ("beta", "adopt")])
            self.assertFalse((root / "beta" / "adopt-pending").exists())


if __name__ == "__main__":
    unittest.main()
