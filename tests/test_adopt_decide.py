"""Adopt-or-build decisions: record_decision writes a system case, and held keys leave open_questions."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import adopt_cases  # noqa: E402

URL = "https://example.com/foo"
PRIOR_ART = """searched: 2026-12-01 status: done
rows:
- Foo https://example.com/foo | label: use | license: MIT | stars: 10 | last commit: 2026-01-01 | reason: close match
"""


class RecordDecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fdir = Path(tmp.name) / "feature-x"
        self.fdir.mkdir()
        (self.fdir / "prior-art.md").write_text(PRIOR_ART, encoding="utf-8")

    def cases_lines(self):
        p = self.fdir / adopt_cases.CASES
        if not p.is_file():
            return []
        return [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    def test_record_decision_appends_one_system_case_with_empty_owner_reason(self):
        case, created = adopt_cases.record_decision(self.fdir, URL, "adopt", "license ok")
        self.assertTrue(created)
        lines = self.cases_lines()
        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(row["decidedBy"], "system")
        self.assertEqual(row["ownerReason"], "")
        self.assertEqual(row["answer"], "adopt")
        self.assertEqual(row["url"], URL)
        self.assertEqual(case, row)

    def test_second_call_with_same_key_returns_existing_and_writes_nothing(self):
        first, created1 = adopt_cases.record_decision(self.fdir, URL, "adopt", "license ok")
        second, created2 = adopt_cases.record_decision(self.fdir, URL, "build", "other")
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(second, first)
        self.assertEqual(len(self.cases_lines()), 1)

    def test_rejects_an_answer_outside_the_allowed_set(self):
        with self.assertRaises(adopt_cases.AdoptAnswerError):
            adopt_cases.record_decision(self.fdir, URL, "maybe", "x")
        self.assertEqual(self.cases_lines(), [])


class HeldExclusionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fdir = Path(tmp.name) / "feature-y"
        self.fdir.mkdir()
        (self.fdir / "prior-art.md").write_text(PRIOR_ART, encoding="utf-8")

    def test_a_held_key_is_absent_from_open_questions(self):
        self.assertEqual(len(adopt_cases.open_questions(self.fdir)), 1)
        (self.fdir / adopt_cases.HELD).write_text(
            json.dumps({"key": URL}) + "\n\nnot json\n", encoding="utf-8")
        self.assertEqual(adopt_cases.open_questions(self.fdir), [])

    def test_without_a_held_file_open_questions_is_unchanged(self):
        self.assertFalse((self.fdir / adopt_cases.HELD).exists())
        questions = adopt_cases.open_questions(self.fdir)
        self.assertEqual(questions, ["Adopt or build `Foo`?"])

    # Deferred to step 3 (needs classify and hold):
    # - protected case (new url, same name as an answered row)
    # - unrecognised-licence case (held, absent from adopt-cases.jsonl)


if __name__ == "__main__":
    unittest.main()
