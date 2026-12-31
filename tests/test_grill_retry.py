"""Tests for the grill retry after a failed cloud round.

Verifies two contracts:
1. When the model call is killed (SIGKILL), the session is retained and
   a subsequent Retry re-runs the last round under the same session id
   with the same transcript intact.
2. Stderr warnings from lane-registry / dashboard-settings with no
   failed round are NOT rendered as the error in the Error area.
"""
import json
import sys
import unittest
from unittest.mock import patch, MagicMock
from io import StringIO
from pathlib import Path
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.core import grill, store


class TestGrillRetryAfterSigKill(unittest.TestCase):
    """A SIGKILL'd model call is followed by a successful Retry with the same transcript."""

    def test_retry_after_sigkill_reruns_last_round(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            slug = "test-slug"
            sid = "test-sid"

            feature_dir = Path(tmpdir) / slug
            grill_dir = feature_dir / ".grill"
            grill_dir.mkdir(parents=True)
            (feature_dir / "request.md").write_text("Test feature\n")

            meta = {
                "id": sid,
                "feature": slug,
                "node": "feature",
                "provider": "claude",
                "account": "test-account",
                "started": "2026-01-01T00:00:00",
                "saved": False,
                "seeded": True,
                "turns": 1,
            }
            (grill_dir / f"{sid}.json").write_text(json.dumps(meta))

            # Transcript before the failure
            transcript_before = [
                {"role": "user", "text": "Q1?"},
                {"role": "assistant", "text": "A1"},
            ]

            stderr_capture = StringIO()

            call_count = {"n": 0}

            with patch("server.core.grill._call") as mock_call, \
                 patch("sys.stderr", stderr_capture), \
                 patch("server.core.grill.repos_root", return_value=Path(tmpdir)):

                def mock_call_side_effect(method, path, body=None, timeout=30, stream=False):
                    call_count["n"] += int(method == "POST" and "/message" in path and bool(stream))
                    if method == "POST" and "/message" in path and stream:
                        # First call: yield a SIGKILL error
                        if call_count["n"] == 1:
                            mock_resp = MagicMock()
                            mock_resp.__enter__ = MagicMock(return_value=mock_resp)
                            mock_resp.__exit__ = MagicMock(return_value=False)
                            error_event = 'data: {"type": "error", "error": "claude -p failed: exit=137 signal=SIGKILL"}\n\n'
                            mock_resp.__iter__.return_value = iter([error_event.encode("utf-8")])
                            return mock_resp
                        # Second call (Retry): yield a successful response
                        else:
                            mock_resp = MagicMock()
                            mock_resp.__enter__ = MagicMock(return_value=mock_resp)
                            mock_resp.__exit__ = MagicMock(return_value=False)
                            text_event = 'data: {"type": "text", "text": "A1-retry"}\n\n'
                            done_event = 'data: {"type": "done"}\n\n'
                            mock_resp.__iter__.return_value = iter([
                                text_event.encode("utf-8"),
                                done_event.encode("utf-8"),
                            ])
                            return mock_resp
                    return MagicMock()

                mock_call.side_effect = mock_call_side_effect

                # Step 1: Drive the failed turn
                frames = list(grill.stream_turn(slug, sid, "Q1?", root=Path(tmpdir)))
                error_frame = None
                for frame in frames:
                    if isinstance(frame, str) and frame.startswith("data:"):
                        try:
                            parsed = json.loads(frame[5:])
                            if parsed.get("type") == "error":
                                error_frame = parsed
                                break
                        except json.JSONDecodeError:
                            pass
                self.assertIsNotNone(error_frame, "Expected an error frame after SIGKILL")
                self.assertEqual(error_frame.get("code"), "interviewer_killed")

                # Step 2: Verify the session is retained (not discarded)
                saved_meta_path = grill_dir / f"{sid}.json"
                self.assertTrue(saved_meta_path.exists(), "Session meta must be retained after failure")
                saved_meta = json.loads(saved_meta_path.read_text())
                self.assertIn("failed", saved_meta, "Failed state must be recorded")
                self.assertEqual(saved_meta["failed"]["signal"], "SIGKILL")
                self.assertEqual(saved_meta["failed"]["last_round"], 2)

                # Step 3: Call retry_session — must succeed, not raise "no such grill session"
                result = grill.retry_session(slug, sid, root=Path(tmpdir))
                self.assertEqual(result["session_id"], sid)
                self.assertEqual(result["round"], 2)
                self.assertNotIn("failed", grill.load_meta(slug, sid, root=Path(tmpdir)),
                                 "Retry must clear the failed state")

                # Step 4: Re-run the last round via stream_turn — must succeed
                frames_after_retry = list(grill.stream_turn(slug, sid, "Q1?", root=Path(tmpdir)))
                text_frames = [f for f in frames_after_retry
                               if isinstance(f, str) and f.startswith("data:")]
                self.assertTrue(any("A1-retry" in f for f in text_frames),
                                "Retry must re-run the round and return content")


class TestStderrWarningsNotShownAsError(unittest.TestCase):
    """Stderr warnings without a failure are not rendered as the error."""

    def test_stderr_warnings_without_failure_not_shown_as_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            slug = "test-slug"
            sid = "test-sid"

            feature_dir = Path(tmpdir) / slug
            grill_dir = feature_dir / ".grill"
            grill_dir.mkdir(parents=True)
            (feature_dir / "request.md").write_text("Test feature\n")

            meta = {
                "id": sid,
                "feature": slug,
                "node": "feature",
                "provider": "claude",
                "account": "test-account",
                "started": "2026-01-01T00:00:00",
                "saved": False,
                "seeded": True,
                "turns": 1,
            }
            (grill_dir / f"{sid}.json").write_text(json.dumps(meta))

            stderr_capture = StringIO()

            with patch("server.core.grill._call") as mock_call, \
                 patch("sys.stderr", stderr_capture):

                def mock_call_side_effect(method, path, body=None, timeout=30, stream=False):
                    if method == "POST" and "/message" in path and stream:
                        mock_resp = MagicMock()
                        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
                        mock_resp.__exit__ = MagicMock(return_value=False)
                        # Yield only a done event, no error
                        done_event = 'data: {"type": "done"}\n\n'
                        mock_resp.__iter__.return_value = iter([b'data: {"type": "text", "text": "A1"}\n\n', done_event.encode("utf-8")])
                        return mock_resp
                    return MagicMock()

                mock_call.side_effect = mock_call_side_effect

                # Emit stderr warnings (simulating lane-registry / dashboard-settings)
                print("WARNING: lane-registry: deprecated config key 'foo'", file=sys.stderr, flush=True)
                print("WARNING: dashboard-settings: unused setting 'bar'", file=sys.stderr, flush=True)

                frames = list(grill.stream_turn(slug, sid, "Q1?", root=Path(tmpdir)))

                # No error frame should be yielded
                error_frames = []
                for frame in frames:
                    if isinstance(frame, str) and frame.startswith("data:"):
                        try:
                            parsed = json.loads(frame[5:])
                            if parsed.get("type") == "error":
                                error_frames.append(parsed)
                        except json.JSONDecodeError:
                            pass
                self.assertEqual(error_frames, [],
                                 "No error frame should be yielded when only stderr warnings occurred")

                # The session must NOT be marked as failed
                saved_meta = json.loads((grill_dir / f"{sid}.json").read_text())
                self.assertNotIn("failed", saved_meta,
                                 "Session must not be marked failed when no model failure occurred")

                # The stderr warnings should be in stderr but not in the error display
                stderr_output = stderr_capture.getvalue()
                self.assertIn("lane-registry", stderr_output)
                self.assertIn("dashboard-settings", stderr_output)


if __name__ == "__main__":
    unittest.main()
