"""Tests for the grill stream events (server/core/grill.py: stream_turn).

The model call (grill._call) is stubbed; no real model is reached.
"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from server.core import grill, store


def _events(frames):
    """Parse SSE frames produced by stream_turn into a list of dicts."""
    out = []
    for f in frames:
        text = f if isinstance(f, str) else f.decode("utf-8")
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            out.append(json.loads(text[start:end + 1]))
    return out


class _StubStream:
    """Stands in for the streaming response object returned by grill._call."""

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


class GrillEventsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.slug = store.create_feature("Stream test", "a request", self.root)
        self.sid = "s1"
        self.meta = {"id": self.sid, "feature": self.slug, "node": "feature", "provider": "claude",
                     "account": "test", "started": "2026-01-01T00:00:00", "saved": False, "seeded": False}
        grill.save_meta(self.slug, self.meta, self.root)
        # Avoid reading the feature's files when building the seed.
        p = mock.patch.object(grill, "build_seed", return_value="seed")
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, message, call_stub):
        def call(method, path, body=None, timeout=None, stream=False):
            # stream_turn first reads the transcript for its compaction check (GET /api/chat/<sid>); only the turn uses the stub.
            if method == "GET":
                return {"transcript": []}
            return call_stub(method, path, body=body, timeout=timeout, stream=stream)

        with mock.patch.object(grill, "_call", side_effect=call):
            return list(grill.stream_turn(self.slug, self.sid, message, self.root))

    def test_first_event_is_turn_start(self):
        def ok(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"hi\"}"])

        events = _events(self._run("hello", ok))
        self.assertTrue(events, "stream produced no events")
        self.assertEqual(events[0]["type"], "turn-start")

    def test_raised_exception_yields_exactly_one_error_then_closes(self):
        def boom(method, path, body=None, timeout=None, stream=False):
            raise RuntimeError("boom")

        events = _events(self._run("hello", boom))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("boom", errors[0]["message"])

    def test_slow_stub_yields_timeout_error(self):
        # TURN_TIME_LIMIT_S is read at call time inside stream_turn, so patching the module attribute works.
        limit = 0.05

        def slow(method, path, body=None, timeout=None, stream=False):
            # The stub stands in for the HTTP client: it runs longer than the limit, then the client times out.
            time.sleep(limit * 4)
            raise TimeoutError("timed out")

        with mock.patch.object(grill, "TURN_TIME_LIMIT_S", limit):
            events = _events(self._run("hello", slow))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("timed out", errors[0]["message"])

    def test_retry_does_not_duplicate_history(self):
        def boom(method, path, body=None, timeout=None, stream=False):
            raise RuntimeError("transient")

        def ok(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"ok\"}"])

        self._run("same message", boom)
        self.assertEqual(grill.load_meta(self.slug, self.sid, self.root).get("turns") or 0, 0)

        self._run("same message", ok)
        after_first_success = grill.load_meta(self.slug, self.sid, self.root)["turns"]
        self.assertEqual(after_first_success, 1)

        # A failed attempt at turn 2 must not advance the count, and a retry of that turn reuses its number.
        self._run("second message", boom)
        self.assertEqual(grill.load_meta(self.slug, self.sid, self.root)["turns"], 1)
        self._run("second message", ok)
        self.assertEqual(grill.load_meta(self.slug, self.sid, self.root)["turns"], 2)


    def _relay(self, lines):
        import io
        err = io.StringIO()

        def stub(method, path, body=None, timeout=None, stream=False):
            return _StubStream(lines)

        with mock.patch("sys.stderr", err):
            events = _events(self._run("hello", stub))
        return events, err.getvalue()

    def test_relayed_sigkill_error_marks_failed_and_is_retryable(self):
        frame = {"type": "error", "error": "claude -p failed: exit=null signal=SIGKILL (no stderr, no stdout)"}
        events, err = self._relay(["data: " + json.dumps(frame)])
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0]["retryable"])
        self.assertTrue(errors[0]["killed"])
        failed = grill.load_meta(self.slug, self.sid, self.root)["failed"]
        self.assertEqual(failed["signal"], "SIGKILL")
        self.assertEqual(failed["exit"], "null")
        self.assertIn("at", failed)
        self.assertIn("SIGKILL", failed["message"])
        self.assertEqual(err.count("[grill] turn failed"), 1)
        self.assertIn("exit=null signal=SIGKILL", err)

    def test_normal_stream_sets_no_failure(self):
        events, err = self._relay(["data: {\"type\": \"text\", \"text\": \"hi\"}", "data: not json"])
        self.assertNotIn("failed", grill.load_meta(self.slug, self.sid, self.root))
        self.assertEqual(err, "")
        self.assertFalse([e for e in events if e.get("type") == "error"])

    def test_error_without_exit_text_is_unknown_but_failed(self):
        events, err = self._relay(["data: {\"type\": \"error\", \"error\": \"something odd\"}"])
        failed = grill.load_meta(self.slug, self.sid, self.root)["failed"]
        self.assertEqual((failed["exit"], failed["signal"]), ("unknown", "unknown"))
        self.assertNotIn("killed", [e for e in events if e.get("type") == "error"][0])
        self.assertIn("exit=unknown signal=unknown", err)


    def test_memory_pressure_text_only_when_high(self):
        """Verify that the memory pressure message only appears when actual pressure is high."""
        # Test with LOW pressure (should show exit code/signal)
        def low_pressure(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"error\", \"error\": \"claude -p failed: exit=137 signal=SIGKILL\"}"])
        
        with mock.patch.object(grill, "_read_meminfo", return_value={
            "MemAvailable": "2000000",  # 2GB
            "SwapTotal": "1000000",
            "SwapFree": "900000"  # 90% free, 10% used
        }):
            events = _events(self._run("hello", low_pressure))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("exit=137", errors[0]["message"])
        self.assertNotIn("memory pressure", errors[0]["message"].lower())
        
        # Test with HIGH pressure (should show memory pressure)
        def high_pressure(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"error\", \"error\": \"claude -p failed: exit=137 signal=SIGKILL\"}"])
        
        with mock.patch.object(grill, "_read_meminfo", return_value={
            "MemAvailable": "100000",  # 100MB
            "SwapTotal": "1000000",
            "SwapFree": "100000"  # 90% used
        }):
            events = _events(self._run("hello", high_pressure))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("memory pressure", errors[0]["message"].lower())

    def test_read_meminfo_fills_the_values_from_proc_meminfo(self):
        """The reader used to skip every key (a guard that was always false), so the kill log said 'unknown' for all three."""
        text = "MemTotal: 100 kB\nMemAvailable:    8000000 kB\nSwapTotal:   2000 kB\nSwapFree:   1500 kB\n"
        with mock.patch("builtins.open", mock.mock_open(read_data=text)):
            info = grill._read_meminfo()
        self.assertEqual(info, {"MemAvailable": "8000000", "SwapTotal": "2000", "SwapFree": "1500"})

    def test_kill_with_enough_memory_says_the_cause_is_not_known(self):
        def killed(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"error\", \"error\": \"claude -p failed: exit=137 signal=SIGKILL\"}"])
        with mock.patch.object(grill, "_read_meminfo", return_value={"MemAvailable": "8000000", "SwapTotal": "1000", "SwapFree": "1000"}):
            events = _events(self._run("hello", killed))
        msg = [e for e in events if e.get("type") == "error"][0]["message"]
        self.assertIn("what sent the signal is not known", msg)
        self.assertIn("7812MB available", msg)

    def test_unknown_memory_makes_no_pressure_claim(self):
        """Missing MemAvailable must not be read as 0MB and must not trigger a memory-pressure claim; the log keeps 'unknown'."""
        import io
        from contextlib import redirect_stderr
        def killed(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"error\", \"error\": \"claude -p failed: exit=137 signal=SIGKILL\"}"])
        err = io.StringIO()
        with mock.patch.object(grill, "_read_meminfo", return_value={"MemAvailable": "unknown", "SwapTotal": "unknown", "SwapFree": "unknown"}), redirect_stderr(err):
            events = _events(self._run("hello", killed))
        msg = [e for e in events if e.get("type") == "error"][0]["message"]
        self.assertNotIn("memory pressure", msg.lower())
        self.assertNotIn("0MB", msg)
        self.assertIn("exit=137", msg)
        self.assertIn("MemAvailable=unknown", err.getvalue())

    def test_chunk_frames_count_as_a_reply(self):
        """The chat plugin streams {"type": "chunk"} frames (routes/chat.py): a turn made of chunks is a reply, no error."""
        def chunks(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"chunk\", \"text\": \"Q1 - which repo?\"}",
                                "data: {\"type\": \"chunk\", \"text\": \" (recommended: agent-manager)\"}",
                                "data: {\"type\": \"final\", \"session\": {}}"])

        events = _events(self._run("hello", chunks))
        self.assertEqual([e for e in events if e.get("type") == "error"], [])

    def test_text_frames_still_count_as_a_reply(self):
        def texts(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"hi\"}"])

        events = _events(self._run("hello", texts))
        self.assertEqual([e for e in events if e.get("type") == "error"], [])

    def test_chunks_with_no_text_are_still_an_empty_reply(self):
        def blank(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"chunk\", \"text\": \"  \"}", "data: {\"type\": \"final\", \"session\": {}}"])

        events = _events(self._run("hello", blank))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("Empty response", errors[0]["message"])

    def test_empty_reply_on_a_local_session_names_the_model_not_the_account(self):
        local = dict(self.meta, provider="local", model="ornith:35b", account=None)
        grill.save_meta(self.slug, local, self.root)

        def empty_stream(method, path, body=None, timeout=None, stream=False):
            return _StubStream([])

        events = _events(self._run("hello", empty_stream))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("ornith:35b", errors[0]["message"])
        self.assertNotIn("account", errors[0]["message"])
        self.assertNotIn("usage limits", errors[0]["message"])

    def test_empty_reply_on_a_claude_session_keeps_the_account_hint(self):
        self.assertIn("account or usage limits", grill.empty_reply_message({"provider": "claude"}))

    def test_empty_stream_shows_different_message(self):
        """Verify that an empty stream (no content) shows a distinct error message."""
        def empty_stream(method, path, body=None, timeout=None, stream=False):
            return _StubStream([])
        
        events = _events(self._run("hello", empty_stream))
        errors = [e for e in events if e.get("type") == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("Empty response", errors[0]["message"])
        self.assertFalse(errors[0].get("retryable"))

    def test_text_events_are_forwarded_in_order(self):
        def two(method, path, body=None, timeout=None, stream=False):
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"a\"}",
                                "data: {\"type\": \"text\", \"text\": \"b\"}"])

        events = _events(self._run("hello", two))
        self.assertEqual([e["type"] for e in events], ["turn-start", "text", "text"])
        self.assertEqual([e["text"] for e in events[1:]], ["a", "b"])

    def test_turn_request_carries_the_message(self):
        sent = []

        def ok(method, path, body=None, timeout=None, stream=False):
            sent.append((method, path, body))
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"ok\"}"])

        self._run("what is the scope?", ok)
        self.assertEqual(sent, [("POST", f"/api/chat/{self.sid}/message", {"message": "what is the scope?"})])

    def test_turn_is_sent_with_the_time_limit(self):
        seen = []

        def ok(method, path, body=None, timeout=None, stream=False):
            seen.append(timeout)
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"ok\"}"])

        with mock.patch.object(grill, "TURN_TIME_LIMIT_S", 7):
            self._run("hello", ok)
        self.assertEqual(seen, [7])

    def test_transcript_is_read_before_the_turn(self):
        calls = []

        def call(method, path, body=None, timeout=None, stream=False):
            calls.append((method, path))
            if method == "GET":
                return {"transcript": []}
            return _StubStream(["data: {\"type\": \"text\", \"text\": \"ok\"}"])

        with mock.patch.object(grill, "_call", side_effect=call):
            list(grill.stream_turn(self.slug, self.sid, "hello", self.root))
        self.assertEqual(calls[0][0], "GET")
        self.assertIn(self.sid, calls[0][1])
        self.assertEqual(calls[1], ("POST", f"/api/chat/{self.sid}/message"))


if __name__ == "__main__":
    unittest.main()
