"""Tests for server/core/startup_sync.py: the once-per-start sync runs in the background, once, and never takes the server down."""
import socket
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import startup_sync


class StartupSyncTests(unittest.TestCase):
    def setUp(self):
        startup_sync._reset_for_tests()
        self.addCleanup(startup_sync._reset_for_tests)

    def test_start_returns_at_once_while_a_slow_sync_is_still_running_and_health_says_so(self):
        gate, entered = threading.Event(), threading.Event()

        def slow():
            entered.set()
            gate.wait(5)
        self.assertEqual(startup_sync.status()["state"], "not started")
        thread = startup_sync.start(slow)
        self.assertIsNotNone(thread)
        self.assertTrue(entered.wait(2))
        self.assertTrue(thread.is_alive(), "the caller is free to go on and listen while the sync runs")
        self.assertTrue(thread.daemon)
        st = startup_sync.status()
        self.assertEqual((st["state"], st["finishedAt"]), ("running", None))
        self.assertTrue(st["startedAt"])
        gate.set()
        thread.join(2)
        st = startup_sync.status()
        self.assertEqual((st["state"], st["error"]), ("done", None))
        self.assertTrue(st["finishedAt"])

    def test_a_sync_that_raises_is_recorded_as_failed_and_nothing_propagates(self):
        def broken():
            raise RuntimeError("one feature is unreadable")
        logging_off = __import__("logging").getLogger("feature-forge")
        saved = logging_off.disabled
        logging_off.disabled = True
        self.addCleanup(lambda: setattr(logging_off, "disabled", saved))
        thread = startup_sync.start(broken)
        thread.join(2)
        st = startup_sync.status()
        self.assertEqual(st["state"], "failed")
        self.assertIn("one feature is unreadable", st["error"])

    def test_only_one_run_per_process(self):
        calls = []
        first = startup_sync.start(lambda: calls.append(1))
        first.join(2)
        self.assertIsNone(startup_sync.start(lambda: calls.append(2)))
        self.assertEqual(calls, [1])

    def test_no_sync_when_another_feature_forge_already_serves_the_port(self):
        calls = []
        self.assertIsNone(startup_sync.start(lambda: calls.append(1), already_serving=True))
        st = startup_sync.status()
        self.assertEqual(st["state"], "skipped")
        self.assertIn("already serving", st["error"])
        self.assertEqual(calls, [])

    def test_port_in_use_sees_a_listener_and_a_closed_port(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        try:
            self.assertTrue(startup_sync.port_in_use("127.0.0.1", port))
        finally:
            server.close()
        self.assertFalse(startup_sync.port_in_use("127.0.0.1", port))


try:
    from server import app as appmod
except ImportError:
    appmod = None


@unittest.skipIf(appmod is None, "flask is not installed")
class HealthTests(unittest.TestCase):
    def test_health_keeps_its_exact_answer_and_the_sync_state_has_its_own_route(self):
        startup_sync._reset_for_tests()
        client = appmod.app.test_client()
        self.assertEqual(client.get("/api/health").get_json(), {"ok": True})
        self.assertEqual(client.get("/api/startup-sync").get_json(), {"state": "not started", "startedAt": None, "finishedAt": None, "error": None})

    def test_the_main_block_starts_the_sync_in_the_background_before_listening(self):
        src = (Path(appmod.__file__)).read_text(encoding="utf-8")
        main = src[src.index('if __name__ == "__main__":'):]
        self.assertIn("startup_sync.start(_run_startup_sync", main)
        self.assertLess(main.index("startup_sync.start("), main.index("app.run("))
        self.assertNotIn("\n        _run_startup_sync()\n", main, "the sync is never called directly before app.run again")


if __name__ == "__main__":
    unittest.main()
