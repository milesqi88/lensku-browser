"""Unit tests for src/mcp_server.py and src/human_input.py (stdlib-only)."""
from __future__ import annotations

import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import mcp_server
from src import profile_store as ps
from src.human_input import BehaviorTraits, HumanInput
from tests.test_proxy_relay import _start_mock_http_proxy


class TestMCPServer(unittest.TestCase):
    def setUp(self):
        self._orig = (ps.BASE, ps.PROFILES_DIR, ps.UDD_DIR, ps.RUN_DIR)
        self.tmp = Path(tempfile.mkdtemp(prefix="lensku-test-mcp-"))
        ps.BASE = self.tmp
        ps.PROFILES_DIR = self.tmp / "profiles"
        ps.UDD_DIR = self.tmp / "udd"
        ps.RUN_DIR = self.tmp / "run"

    def tearDown(self):
        ps.BASE, ps.PROFILES_DIR, ps.UDD_DIR, ps.RUN_DIR = self._orig
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_protocol_handshake_and_tools_list(self):
        init = mcp_server.dispatch({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"},
        })
        self.assertEqual(init["result"]["serverInfo"]["name"], "lensku-browser")
        self.assertIsNone(mcp_server.dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(mcp_server.dispatch({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"], {})

        tools = mcp_server.dispatch({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(len(tools), 13)
        self.assertIn("list_profiles", names)
        self.assertIn("test_proxy", names)
        self.assertIn("human_click", names)

        unknown = mcp_server.dispatch({"jsonrpc": "2.0", "id": 4, "method": "nope/method"})
        self.assertEqual(unknown["error"]["code"], -32601)

    def test_profile_lifecycle_and_proxy_redaction_via_mcp(self):
        mock_srv, up_port, stop_mock, _ = _start_mock_http_proxy("mcp_u", "mcp_secret_pw")
        try:
            proxy_url = f"http://mcp_u:mcp_secret_pw@127.0.0.1:{up_port}"

            r1 = mcp_server.dispatch({
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "create_profile",
                    "arguments": {
                        "name": "agent_us",
                        "preset": "win-nvidia-rtx3060",
                        "proxy": proxy_url,
                        "timezone": "America/New_York",
                    },
                },
            })
            txt1 = r1["result"]["content"][0]["text"]
            self.assertFalse(r1["result"].get("isError"))
            self.assertNotIn("mcp_secret_pw", txt1)
            self.assertIn("mcp_u:***@127.0.0.1", txt1)

            r2 = mcp_server.dispatch({
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "list_profiles", "arguments": {}},
            })
            txt2 = r2["result"]["content"][0]["text"]
            self.assertIn("agent_us", txt2)
            self.assertNotIn("mcp_secret_pw", txt2)

            r3 = mcp_server.dispatch({
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {"name": "test_proxy", "arguments": {"name": "agent_us"}},
            })
            txt3 = r3["result"]["content"][0]["text"]
            self.assertIn("[PASS]", txt3)
            self.assertNotIn("mcp_secret_pw", txt3)

            r4 = mcp_server.dispatch({
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "update_profile",
                    "arguments": {"name": "agent_us", "timezone": "Europe/London"},
                },
            })
            self.assertIn("Europe/London", r4["result"]["content"][0]["text"])

            # Unknown tool returns tool-level error rather than JSON-RPC protocol error
            r5 = mcp_server.dispatch({
                "jsonrpc": "2.0",
                "id": 14,
                "method": "tools/call",
                "params": {"name": "nonexistent_tool", "arguments": {}},
            })
            self.assertTrue(r5["result"]["isError"])
        finally:
            stop_mock.set()
            mock_srv.close()


class TestHumanInput(unittest.TestCase):
    def test_per_seed_traits_deterministic_and_distinct(self):
        t1a = BehaviorTraits.from_seed("aaaa1111bbbb2222")
        t1b = BehaviorTraits.from_seed("aaaa1111bbbb2222")
        t2 = BehaviorTraits.from_seed("cccc3333dddd4444")
        self.assertEqual(t1a, t1b)
        self.assertNotEqual(t1a, t2)

    def test_click_type_and_scroll_dispatch_realistic_events(self):
        events: list[tuple[str, dict]] = []

        def fake_send(method: str, params: dict):
            events.append((method, params))
            return {}

        with mock.patch("src.human_input.time.sleep", return_value=None):
            hi = HumanInput(fake_send, rng=random.Random(42), seed="1234567890abcdef")
            hi.click(240.0, 180.0)
            hi.type_text("Ab1!")
            hi.scroll(360)

        mouse_moves = [p for m, p in events if m == "Input.dispatchMouseEvent" and p["type"] == "mouseMoved"]
        mouse_press = [p for m, p in events if m == "Input.dispatchMouseEvent" and p["type"] == "mousePressed"]
        key_downs = [p for m, p in events if m == "Input.dispatchKeyEvent" and p["type"] == "keyDown"]
        wheels = [p for m, p in events if m == "Input.dispatchMouseEvent" and p["type"] == "mouseWheel"]

        self.assertGreater(len(mouse_moves), 5)
        self.assertEqual(len(mouse_press), 1)
        self.assertEqual(mouse_press[0]["force"], 0.5)
        self.assertEqual([k["code"] for k in key_downs], ["KeyA", "KeyB", "Digit1", "Digit1"])
        self.assertEqual(key_downs[0].get("modifiers"), 8)
        self.assertEqual(key_downs[3].get("modifiers"), 8)
        self.assertEqual(len(wheels), 3)


if __name__ == "__main__":
    unittest.main()
