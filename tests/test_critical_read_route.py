"""Tests for the read-only critical route (GET /api/critical) in server/app.py through Flask's test client.
Plain unittest; skipped where flask or markdown is not installed. The dashboard fetch is replaced, so no test reaches the network."""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))
_skip_reason = "flask and markdown are not installed"
try:
    from server import app as appmod
except ImportError as _e:
    _missing = getattr(_e, "name", None)
    if _missing in ("flask", "markdown") or (_missing and _missing.startswith("flask.")):
        appmod = None
        _skip_reason = f"{_missing} is not installed"
    else:
        raise

REAL_FETCH = appmod._fetch_dashboard_critical if appmod is not None else None
LIST = [{"type": "feature", "id": "alpha"}, {"type": "feature", "id": "beta"}]


@unittest.skipIf(appmod is None, _skip_reason)
class CriticalReadRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        saved = appmod._fetch_dashboard_critical
        self.addCleanup(lambda: setattr(appmod, "_fetch_dashboard_critical", saved))
        self.client = appmod.create_app(Path(tmp.name)).test_client()

    def replace_fetch(self, fake):
        appmod._fetch_dashboard_critical = fake

    def test_dashboard_answers_so_get_returns_its_list_with_200(self):
        self.replace_fetch(lambda: list(LIST))
        r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["items"], LIST)
        self.assertIn("dashboard_url", body)

    def test_dashboard_unreachable_timeout_gives_503_with_exact_body(self):
        def boom():
            raise TimeoutError("timed out")
        self.replace_fetch(boom)
        r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json(), {"error": "dashboard unavailable"})

    def test_dashboard_connection_error_gives_503_with_exact_body(self):
        def boom():
            raise urllib.error.URLError("connection refused")
        self.replace_fetch(boom)
        r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json(), {"error": "dashboard unavailable"})

    def test_dashboard_non_2xx_gives_503(self):
        def boom():
            raise urllib.error.HTTPError("http://x/api/critical", 500, "server error", None, None)
        self.replace_fetch(boom)
        r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json(), {"error": "dashboard unavailable"})

    def test_unparseable_dashboard_body_gives_503(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"<html>not json")):
            self.replace_fetch(REAL_FETCH)
            r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json(), {"error": "dashboard unavailable"})

    def test_real_fetch_passes_a_two_second_timeout(self):
        seen = {}

        def fake_urlopen(url, timeout=None):
            seen["timeout"] = timeout
            seen["url"] = url
            return io.BytesIO(json.dumps({"items": LIST}).encode())

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            self.replace_fetch(REAL_FETCH)
            r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(seen["timeout"], 2)
        self.assertTrue(seen["url"].endswith("/api/critical"))
        self.assertEqual(r.get_json()["items"], LIST)

    def test_non_2xx_response_without_exception_gives_503(self):
        class Resp(io.BytesIO):
            status = 500
        body = json.dumps({"items": LIST}).encode()
        with mock.patch("urllib.request.urlopen", return_value=Resp(body)):
            self.replace_fetch(REAL_FETCH)
            r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json(), {"error": "dashboard unavailable"})

    def test_success_body_has_exactly_items_and_dashboard_url(self):
        self.replace_fetch(lambda: list(LIST))
        r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(set(body.keys()), {"items", "dashboard_url"})
        self.assertEqual(body["items"], LIST)

    def test_dashboard_json_without_items_gives_503(self):
        payload = io.BytesIO(json.dumps({"other": 1}).encode())
        with mock.patch("urllib.request.urlopen", return_value=payload):
            self.replace_fetch(REAL_FETCH)
            r = self.client.get("/api/critical")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json(), {"error": "dashboard unavailable"})

    def test_post_to_critical_and_clear_are_not_routes(self):
        self.replace_fetch(lambda: list(LIST))
        for path in ("/api/critical", "/api/critical/clear"):
            r = self.client.post(path, json={"type": "feature", "id": "alpha"})
            self.assertIn(r.status_code, (404, 405), (path, r.status_code))


if __name__ == "__main__":
    unittest.main()
