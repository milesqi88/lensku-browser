"""Unit and loopback integration tests for src/proxy_relay.py (stdlib-only)."""
from __future__ import annotations

import asyncio
import base64
import socket
import struct
import threading
import unittest
from pathlib import Path

from src import profile_store as ps
from src import proxy_relay


def _start_mock_http_proxy(expected_user: str, expected_pass: str):
    """Run a local mock HTTP proxy requiring Basic Auth (handles GET & CONNECT)."""
    seen: list[bytes] = []
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(32)
    stop = threading.Event()
    expected_hdr = (
        b"proxy-authorization: basic "
        + base64.b64encode(f"{expected_user}:{expected_pass}".encode("utf-8")).lower()
    )

    def handle_conn(conn: socket.socket):
        try:
            conn.settimeout(5)
            data = b""
            while b"\r\n\r\n" not in data and len(data) < 16384:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            seen.append(data)
            if expected_hdr not in data.lower():
                conn.sendall(
                    b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                    b"Proxy-Authenticate: Basic realm=\"test\"\r\n"
                    b"Content-Length: 0\r\nConnection: close\r\n\r\n"
                )
                return
            if data.upper().startswith(b"CONNECT "):
                conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                try:
                    payload = conn.recv(4096)
                    if payload:
                        conn.sendall(b"tun:" + payload)
                except OSError:
                    pass
            else:
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        finally:
            conn.close()

    def loop():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=handle_conn, args=(conn,), daemon=True).start()

    th = threading.Thread(target=loop, daemon=True)
    th.start()
    return srv, port, stop, seen


def _start_mock_socks5_proxy(expected_user: str, expected_pass: str):
    """Run a local mock SOCKS5 proxy requiring RFC 1929 Username/Password Auth."""
    seen_creds: list[tuple[str, str]] = []
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(32)
    stop = threading.Event()

    def recv_n(conn: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise EOFError
            buf.extend(chunk)
        return bytes(buf)

    def handle_conn(conn: socket.socket):
        try:
            conn.settimeout(5)
            ver_n = recv_n(conn, 2)
            methods = recv_n(conn, ver_n[1])
            if 0x02 not in methods:
                conn.sendall(b"\x05\xff")
                return
            conn.sendall(b"\x05\x02")
            av = recv_n(conn, 2)
            u = recv_n(conn, av[1]).decode("utf-8")
            pl = recv_n(conn, 1)[0]
            p = recv_n(conn, pl).decode("utf-8")
            seen_creds.append((u, p))
            if u != expected_user or p != expected_pass:
                conn.sendall(b"\x01\x01")
                return
            conn.sendall(b"\x01\x00")
            req = recv_n(conn, 4)
            atyp = req[3]
            if atyp == 0x01:
                recv_n(conn, 4)
            elif atyp == 0x03:
                dlen = recv_n(conn, 1)[0]
                recv_n(conn, dlen)
            elif atyp == 0x04:
                recv_n(conn, 16)
            recv_n(conn, 2)
            conn.sendall(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x50")
            try:
                msg = conn.recv(4096)
                if msg:
                    conn.sendall(b"s5:" + msg)
            except OSError:
                pass
        except Exception:
            pass
        finally:
            conn.close()

    def loop():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=handle_conn, args=(conn,), daemon=True).start()

    th = threading.Thread(target=loop, daemon=True)
    th.start()
    return srv, port, stop, seen_creds


class TestProxyRelay(unittest.TestCase):
    def test_http_basic_get_connect_and_concurrency(self):
        srv, up_port, stop, _seen = _start_mock_http_proxy("alice", "p@ss:1")
        try:
            async def run():
                relay, info = await proxy_relay.start_relay_server(
                    f"http://alice:p%40ss%3A1@127.0.0.1:{up_port}"
                )
                try:
                    async def one_connect(i: int):
                        r, w = await asyncio.open_connection("127.0.0.1", info["port"])
                        w.write(b"CONNECT example.test:443 HTTP/1.1\r\nHost: example.test:443\r\n\r\n")
                        await w.drain()
                        head = await r.readuntil(b"\r\n\r\n")
                        self.assertIn(b"200 Connection Established", head)
                        msg = f"msg-{i}".encode()
                        w.write(msg)
                        await w.drain()
                        reply = await r.readexactly(len(b"tun:") + len(msg))
                        w.close()
                        self.assertEqual(reply, b"tun:" + msg)

                    await asyncio.gather(*(one_connect(i) for i in range(8)))

                    # Plain GET
                    r, w = await asyncio.open_connection("127.0.0.1", info["port"])
                    w.write(b"GET http://example.test/ HTTP/1.1\r\nHost: example.test\r\n\r\n")
                    await w.drain()
                    body = await r.read(4096)
                    w.close()
                    self.assertTrue(body.endswith(b"ok"))
                finally:
                    relay.close()

            asyncio.run(run())
        finally:
            stop.set()
            srv.close()

    def test_socks5_rfc1929_and_concurrency(self):
        srv, up_port, stop, seen = _start_mock_socks5_proxy("bob", "secret99")
        try:
            async def run():
                relay, info = await proxy_relay.start_relay_server(
                    f"socks5://bob:secret99@127.0.0.1:{up_port}"
                )
                try:
                    async def one_client(i: int):
                        r, w = await asyncio.open_connection("127.0.0.1", info["port"])
                        w.write(b"\x05\x01\x00")
                        await w.drain()
                        self.assertEqual(await r.readexactly(2), b"\x05\x00")
                        dom = b"example.test"
                        w.write(b"\x05\x01\x00\x03" + bytes([len(dom)]) + dom + struct.pack("!H", 443))
                        await w.drain()
                        rep = await r.readexactly(10)
                        self.assertEqual(rep[1], 0x00)
                        msg = f"p{i}".encode()
                        w.write(msg)
                        await w.drain()
                        out = await r.readexactly(len(b"s5:") + len(msg))
                        w.close()
                        self.assertEqual(out, b"s5:" + msg)

                    await asyncio.gather(*(one_client(i) for i in range(6)))
                finally:
                    relay.close()

            asyncio.run(run())
            self.assertEqual(len(seen), 6)
            self.assertTrue(all(c == ("bob", "secret99") for c in seen))
        finally:
            stop.set()
            srv.close()

    def test_proxy_probe_http_success_and_407(self):
        srv, up_port, stop, _ = _start_mock_http_proxy("demo", "goodpass")
        try:
            ok_res = proxy_relay.test_proxy(f"http://demo:goodpass@127.0.0.1:{up_port}", timeout=3.0)
            self.assertTrue(ok_res["ok"], ok_res)
            self.assertIn("200", ok_res["detail"])

            bad_res = proxy_relay.test_proxy(f"http://demo:wrongpass@127.0.0.1:{up_port}", timeout=3.0)
            self.assertFalse(bad_res["ok"], bad_res)
            self.assertIn("407", bad_res["detail"])
            self.assertNotIn("wrongpass", str(bad_res))
        finally:
            stop.set()
            srv.close()

    def test_proxy_probe_socks5_success_and_auth_failure(self):
        srv, up_port, stop, _ = _start_mock_socks5_proxy("demo", "goodpass")
        try:
            ok_res = proxy_relay.test_proxy(f"socks5://demo:goodpass@127.0.0.1:{up_port}", timeout=3.0)
            self.assertTrue(ok_res["ok"], ok_res)

            bad_res = proxy_relay.test_proxy(f"socks5://demo:wrong@127.0.0.1:{up_port}", timeout=3.0)
            self.assertFalse(bad_res["ok"], bad_res)
            self.assertIn("authentication failed", bad_res["detail"].lower())

            noauth_res = proxy_relay.test_proxy(f"socks5://127.0.0.1:{up_port}", timeout=3.0)
            self.assertFalse(noauth_res["ok"], noauth_res)
        finally:
            stop.set()
            srv.close()

    def test_subprocess_relay_hides_credentials_from_cmdline(self):
        proc, info = ps._start_proxy_relay("socks5://user1:supersecretpw@127.0.0.1:1080")
        try:
            self.assertTrue(info["local_proxy"].startswith("socks5://127.0.0.1:"))
            cmdline_file = Path(f"/proc/{proc.pid}/cmdline")
            if cmdline_file.exists():
                self.assertNotIn(b"supersecretpw", cmdline_file.read_bytes())
        finally:
            ps._terminate_pid(proc.pid, timeout=2.0)
            try:
                proc.wait(timeout=2.0)
            except Exception:
                pass


if __name__ == "__main__":
    unittest.main()
