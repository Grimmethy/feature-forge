"""Unit tests for server/core/grill_rounds.py: parse_round, read_open_round, write_answers."""
import tempfile
import unittest
from pathlib import Path

from server.core import grill_rounds


class TestParseRound(unittest.TestCase):
    """Tests for parse_round()."""

    def test_empty_text(self):
        self.assertEqual(grill_rounds.parse_round(""), [])

    def test_single_question_with_recommended(self):
        text = "Q1 - which repo?: Pick a repo\n-> alpha\n"
        questions = grill_rounds.parse_round(text)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["number"], 1)
        self.assertEqual(questions[0]["title"], "which repo?")
        self.assertEqual(questions[0]["recommended"], "alpha")

    def test_question_without_recommended(self):
        text = "Q1 - what to build?: What should we build?\n"
        questions = grill_rounds.parse_round(text)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["number"], 1)
        self.assertEqual(questions[0]["recommended"], "")

    def test_bot_decided_section(self):
        text = "Q1 - which repo?:\nDecided by the bot, say no to undo\n- alpha\n- beta\n"
        questions = grill_rounds.parse_round(text)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["bot_decided"], ["alpha", "beta"])

    def test_multiple_questions(self):
        text = "Q1 - first?:\nQ2 - second?:\n"
        questions = grill_rounds.parse_round(text)
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]["number"], 1)
        self.assertEqual(questions[1]["number"], 2)


class TestReadOpenRound(unittest.TestCase):
    """Tests for read_open_round()."""

    def test_no_grill_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = grill_rounds.read_open_round("test-slug", Path(tmp))
            self.assertIsNone(result)

    def test_no_round_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            grill_dir = Path(tmp) / "features" / "test-slug" / "grill"
            grill_dir.mkdir(parents=True)
            result = grill_rounds.read_open_round("test-slug", Path(tmp))
            self.assertIsNone(result)

    def test_round_without_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            grill_dir = Path(tmp) / "features" / "test-slug" / "grill"
            grill_dir.mkdir(parents=True)
            round_file = grill_dir / "round-1.md"
            round_file.write_text("Q1 - test?:\n")
            result = grill_rounds.read_open_round("test-slug", Path(tmp))
            self.assertIsNotNone(result)
            self.assertEqual(result["number"], 1)
            self.assertEqual(len(result["questions"]), 1)

    def test_round_with_answers_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            grill_dir = Path(tmp) / "features" / "test-slug" / "grill"
            grill_dir.mkdir(parents=True)
            (grill_dir / "round-1.md").write_text("Q1 - first?:\n")
            (grill_dir / "answers-1.md").write_text("Q1 yes.\n")
            (grill_dir / "round-2.md").write_text("Q2 - second?:\n")
            result = grill_rounds.read_open_round("test-slug", Path(tmp))
            self.assertIsNotNone(result)
            self.assertEqual(result["number"], 2)


class TestWriteAnswers(unittest.TestCase):
    """Tests for write_answers()."""

    def test_writes_answers_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = grill_rounds.write_answers("test-slug", 1, "Q1 yes.\n", Path(tmp))
            self.assertTrue(path.exists())
            self.assertEqual(path.name, "answers-1.md")
            self.assertEqual(path.read_text(), "Q1 yes.\n")

    def test_creates_grill_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = grill_rounds.write_answers("test-slug", 1, "Q1 yes.\n", Path(tmp))
            self.assertTrue(path.parent.is_dir())


if __name__ == "__main__":
    unittest.main()
