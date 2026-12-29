"""Unit and HTTP security tests for src/webui.py (stdlib-only)."""
from __future__ import annotations

import http.client
import json
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from src import profile_store as ps
from src import webui
from tests.test_proxy_relay import _start_mock_http_proxy


class TestWebUI(unittest.TestCase):
    def setUp(self):
        self._orig = (ps.BASE, ps.PROFILES_DIR, ps.UDD_DIR, ps.RUN_DIR)
        self.tmp = Path(tempfile.mkdtemp(prefix="lensku-test-ui-"))
        ps.BASE = self.tmp
        ps.PROFILES_DIR = self.tmp / "profiles"
        ps.UDD_DIR = self.tmp / "udd"
        ps.RUN_DIR = self.tmp / "run"

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), webui.Handler)
        self.port = self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        ps.BASE, ps.PROFILES_DIR, ps.UDD_DIR, ps.RUN_DIR = self._orig
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _req(self, method: str, path: str, body: dict | None = None, headers: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            hdrs = dict(headers or {})
            payload = None
            if body is not None:
                payload = json.dumps(body).encode("utf-8")
                hdrs.setdefault("Content-Type", "application/json")
            c.request(method, path, body=payload, headers=hdrs)
            r = c.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            c.close()

    def test_security_guards_reject_rebinding_and_cross_site(self):
        # DNS rebinding Host
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.putrequest("GET", "/api/profiles", skip_host=True)
            c.putheader("Host", f"evil.test:{self.port}")
            c.endheaders()
            self.assertEqual(c.getresponse().status, 403)
        finally:
            c.close()

        # Cross-origin Origin header
        st, _ = self._req("GET", "/api/profiles", headers={"Origin": "http://evil.test"})
        self.assertEqual(st, 403)

        # Cross-site Sec-Fetch-Site
        st, _ = self._req("GET", "/api/profiles", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(st, 403)

    def test_crud_redaction_and_proxy_test_endpoints(self):
        st, html = self._req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("Lensku Browser", html)

        st, status_raw = self._req("GET", "/api/status")
        self.assertEqual(st, 200)
        self.assertIn("binary_exists", json.loads(status_raw))

        # Mock authenticated HTTP proxy
        mock_srv, up_port, stop_mock, _ = _start_mock_http_proxy("u_ui", "topsecret_ui")
        try:
            proxy_url = f"http://u_ui:topsecret_ui@127.0.0.1:{up_port}"

            # Pre-save proxy test endpoint
            st, raw = self._req("POST", "/api/proxy/test", body={"proxy": proxy_url})
            self.assertEqual(st, 200, raw)
            self.assertNotIn("topsecret_ui", raw)
            self.assertTrue(json.loads(raw)["ok"])

            # Create profile with auth proxy -> password must never appear in response
            st, raw = self._req(
                "POST",
                "/api/profiles",
                body={"name": "ui_acc", "preset": "win-nvidia-rtx3060", "proxy": proxy_url},
            )
            self.assertEqual(st, 201, raw)
            self.assertNotIn("topsecret_ui", raw)
            self.assertIn("u_ui:***@127.0.0.1", raw)

            # Profile-level proxy test endpoint
            st, raw = self._req("POST", "/api/profiles/ui_acc/test-proxy", body={})
            self.assertEqual(st, 200, raw)
            self.assertNotIn("topsecret_ui", raw)
            self.assertTrue(json.loads(raw)["ok"])

            # Args endpoint also masks password
            st, raw = self._req("GET", "/api/profiles/ui_acc/args")
            self.assertEqual(st, 200, raw)
            self.assertNotIn("topsecret_ui", raw)

            # Update & delete
            st, raw = self._req("PATCH", "/api/profiles/ui_acc", body={"timezone": "Asia/Tokyo"})
            self.assertEqual(st, 200, raw)
            self.assertEqual(json.loads(raw)["raw"]["timezone"], "Asia/Tokyo")

            st, _ = self._req("DELETE", "/api/profiles/ui_acc?udd=1")
            self.assertEqual(st, 200)
        finally:
            stop_mock.set()
            mock_srv.close()


if __name__ == "__main__":
    unittest.main()
