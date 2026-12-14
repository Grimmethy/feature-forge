"""Tests for server/core/readiness_checks.py"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Add server to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.core.readiness_checks import _readiness_warnings


class TestReadinessChecks(unittest.TestCase):
    """Test the four readiness checks."""

    def setUp(self):
        """Create a temp directory with an interview.md for check-4 tests."""
        self.tmpdir = tempfile.mkdtemp()
        self.interview_path = Path(self.tmpdir) / "interview.md"
        self.interview_path.write_text(
            "# Interview\n\n"
            "* OWNER: OVERSEER_MODE=on\n"
            "* ACCEPTANCE: node --test passes with OVERSEER_MODE set\n",
            encoding="utf-8",
        )

    def tearDown(self):
        """Clean up temp files."""
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _make_piece(self, id="test-piece", title="Test Piece", body="Test body", meta=None):
        """Create a piece dict for testing."""
        return {
            "id": id,
            "title": title,
            "body": body,
            "meta": meta or {},
        }

    def test_check1_no_prereq_mention(self):
        """Piece without prereq mentions produces no warning."""
        piece = self._make_piece(body="Just a normal piece")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check1_warnings = [w for w in warnings if "prerequisite" in w]
        self.assertEqual(check1_warnings, [])

    def test_check1_prose_prerequisite_without_dep(self):
        """Piece with 'wait for FF-1' but no dep produces warning."""
        piece = self._make_piece(body="Do this after wait for FF-1 is done")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check1_warnings = [w for w in warnings if "prerequisite" in w]
        self.assertEqual(len(check1_warnings), 1)
        self.assertIn("FF-1", check1_warnings[0])
        self.assertIn("not in dependsOn", check1_warnings[0])

    def test_check1_prose_prerequisite_with_dep(self):
        """Piece with 'wait for FF-1' and after: FF-1 produces no warning."""
        piece = self._make_piece(
            body="Do this after wait for FF-1 is done",
            meta={"after": "FF-1"},
        )
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check1_warnings = [w for w in warnings if "prerequisite" in w]
        self.assertEqual(check1_warnings, [])

    def test_check1_gate_on(self):
        """Piece with 'gate on FF-4' without dep produces warning."""
        piece = self._make_piece(body="Must gate on FF-4 before starting")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check1_warnings = [w for w in warnings if "prerequisite" in w]
        self.assertEqual(len(check1_warnings), 1)
        self.assertIn("FF-4", check1_warnings[0])

    def test_check2_cross_repo_mention_without_facts(self):
        """Piece mentioning another repo without facts produces warning."""
        piece = self._make_piece(body="Read the agent-manager design rules for guidance")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check2_warnings = [w for w in warnings if "cross-repo" in w]
        self.assertEqual(len(check2_warnings), 1)
        self.assertIn("agent-manager", check2_warnings[0])

    def test_check2_cross_repo_with_facts(self):
        """Piece mentioning repo with specific file refs produces no warning."""
        piece = self._make_piece(
            body="Read /media/model-cache/github/agent-manager/plugins.json line 24"
        )
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check2_warnings = [w for w in warnings if "cross-repo" in w]
        self.assertEqual(check2_warnings, [])

    def test_check3_version_string(self):
        """Piece with version string produces warning."""
        piece = self._make_piece(body="Use v2.3.1 of the library")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check3_warnings = [w for w in warnings if "resolve" in w and "version" in w]
        self.assertEqual(len(check3_warnings), 1)

    def test_check3_hex_sha(self):
        """Piece with hex sha produces warning."""
        piece = self._make_piece(body="Commit abc123def456 to the repo")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check3_warnings = [w for w in warnings if "resolve" in w and "sha" in w]
        self.assertEqual(len(check3_warnings), 1)

    def test_check3_look_up(self):
        """Piece with 'look up' produces warning."""
        piece = self._make_piece(body="look up the current tag")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check3_warnings = [w for w in warnings if "resolve" in w and "look up" in w]
        self.assertEqual(len(check3_warnings), 1)

    def test_check4_no_interview(self):
        """No interview.md produces 'decisions not checked' warning."""
        piece = self._make_piece(body="ACCEPTANCE: something must happen")
        warnings = _readiness_warnings("test-slug", [piece], Path(tempfile.mkdtemp()))
        check4_warnings = [w for w in warnings if "decisions not checked" in w]
        self.assertEqual(len(check4_warnings), 1)

    def test_check4_contradiction(self):
        """Contradicting criterion vs decision produces warning."""
        self.interview_path.write_text(
            "# Interview\n\n"
            "* OWNER: watchdogs must not be enabled\n"
            "* ACCEPTANCE: watchdogs must be enabled\n",
            encoding="utf-8",
        )
        piece = self._make_piece(body="ACCEPTANCE: watchdogs must be enabled")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check4_warnings = [w for w in warnings if "contradiction" in w]
        self.assertEqual(len(check4_warnings), 1)

    def test_check4_no_contradiction(self):
        """Matching criterion and decision produces no warning."""
        self.interview_path.write_text(
            "# Interview\n\n"
            "* OWNER: OVERSEER_MODE=on\n"
            "* ACCEPTANCE: OVERSEER_MODE must be on\n",
            encoding="utf-8",
        )
        piece = self._make_piece(body="ACCEPTANCE: OVERSEER_MODE must be on")
        warnings = _readiness_warnings("test-slug", [piece], Path(self.tmpdir))
        check4_warnings = [w for w in warnings if "contradiction" in w]
        self.assertEqual(check4_warnings, [])

    def test_multiple_pieces(self):
        """Multiple pieces each get checked."""
        pieces = [
            self._make_piece(id="p1", body="wait for FF-1"),
            self._make_piece(id="p2", body="look up the tag"),
        ]
        warnings = _readiness_warnings("test-slug", pieces, Path(self.tmpdir))
        self.assertTrue(any("p1" in w for w in warnings))
        self.assertTrue(any("p2" in w for w in warnings))

    def test_empty_todo(self):
        """Empty todo produces no warnings."""
        warnings = _readiness_warnings("test-slug", [], Path(self.tmpdir))
        self.assertEqual(warnings, [])

    def test_none_root(self):
        """None root produces no warnings (early return)."""
        piece = self._make_piece(body="wait for FF-1")
        warnings = _readiness_warnings("test-slug", [piece], None)
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
