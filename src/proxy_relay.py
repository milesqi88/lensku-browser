#!/usr/bin/env python3
"""Local loopback proxy relay for authenticated upstream proxies (stdlib-only).

Chromium's `--proxy-server` flag does not accept embedded `user:pass@`
credentials and silently falls back to direct connections if passed one.
This module runs a minimal asyncio loopback relay bound strictly to 127.0.0.1:

  - Upstream `http://user:pass@host:port` or `https://user:pass@host:port`:
      Exposes an unauthenticated local HTTP proxy (`http://127.0.0.1:<port>`),
      injecting `Proxy-Authorization: Basic ...` on CONNECT and plain HTTP
      requests.
  - Upstream `socks5://user:pass@host:port` or `socks5h://user:pass@host:port`:
      Exposes an unauthenticated local SOCKS5 proxy (`socks5://127.0.0.1:<port>`),
      performing RFC 1929 username/password negotiation with the upstream proxy
      and forwarding the client's SOCKS5 request (including domain ATYP=0x03 for
      remote DNS resolution) verbatim.

Security:
  - Credentials are delivered via stdin JSON (never CLI arguments) so they do
    not appear in process listings (`ps` / `/proc/<pid>/cmdline`).
  - Listens on 127.0.0.1 only.
"""
from __future__ import annotations

import asyncio
import base64
import json
import signal
import socket
import ssl
import struct
import sys
import time
from urllib.parse import unquote, urlsplit

RELAY_SCHEMES = frozenset({"http", "https", "socks5", "socks5h"})
TEST_SCHEMES = frozenset({"http", "https", "socks5", "socks5h", "socks4"})
BUFFER_SIZE = 65536

_SOCKS5_ERRORS = {
    0x01: "general SOCKS server failure",
    0x02: "connection not allowed by ruleset",
    0x03: "network unreachable",
    0x04: "host unreachable",
    0x05: "connection refused",
    0x06: "TTL expired",
    0x07: "command not supported",
    0x08: "address type not supported",
}


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("Connection closed by proxy")
        buf.extend(chunk)
    return bytes(buf)


def test_proxy(
    url: str,
    target_host: str = "example.com",
    target_port: int = 443,
    timeout: float = 8.0,
) -> dict:
    """Test reachability, authentication, and tunnel establishment of a proxy URL.

    Never returns plaintext proxy credentials.
    """
    t0 = time.monotonic()
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in TEST_SCHEMES:
        return {
            "ok": False,
            "scheme": scheme,
            "detail": f"Unsupported proxy scheme {scheme!r}; expected {', '.join(sorted(TEST_SCHEMES))}.",
        }
    host = parts.hostname
    try:
        port = parts.port
    except ValueError as e:
        return {"ok": False, "scheme": scheme, "detail": f"Invalid proxy port: {e}"}
    if not host or port is None:
        return {"ok": False, "scheme": scheme, "detail": "Proxy URL must include host and port."}

    has_auth = parts.username is not None or parts.password is not None
    username = unquote(parts.username) if parts.username is not None else ""
    password = unquote(parts.password) if parts.password is not None else ""
    target = f"{target_host}:{target_port}"

    sock: socket.socket | None = None
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.settimeout(timeout)
        connect_ms = round((time.monotonic() - t0) * 1000, 1)

        if scheme in ("http", "https"):
            if scheme == "https":
                ctx = ssl.create_default_context()
                sock = ctx.wrap_socket(sock, server_hostname=host)
            lines = [
                f"CONNECT {target_host}:{target_port} HTTP/1.1",
                f"Host: {target_host}:{target_port}",
                "Proxy-Connection: close",
            ]
            if has_auth:
                tok = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
                lines.append(f"Proxy-Authorization: Basic {tok}")
            req = ("\r\n".join(lines) + "\r\n\r\n").encode("latin1")
            sock.sendall(req)
            resp = bytearray()
            while b"\r\n\r\n" not in resp and len(resp) < 16384:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                resp.extend(chunk)
            status_line = bytes(resp).split(b"\r\n", 1)[0].decode("latin1", "replace").strip()
            latency_ms = round((time.monotonic() - t0) * 1000, 1)
            parts_st = status_line.split(" ", 2)
            code = int(parts_st[1]) if len(parts_st) >= 2 and parts_st[1].isdigit() else 0
            if code == 200:
                return {
                    "ok": True,
                    "scheme": scheme,
                    "connect_ms": connect_ms,
                    "latency_ms": latency_ms,
                    "target": target,
                    "detail": f"HTTP CONNECT tunnel established ({status_line})",
                }
            if code == 407:
                return {
                    "ok": False,
                    "scheme": scheme,
                    "connect_ms": connect_ms,
                    "latency_ms": latency_ms,
                    "target": target,
                    "detail": "Proxy authentication failed (HTTP 407 Proxy Authentication Required)",
                }
            return {
                "ok": False,
                "scheme": scheme,
                "connect_ms": connect_ms,
                "latency_ms": latency_ms,
                "target": target,
                "detail": f"Proxy rejected CONNECT tunnel ({status_line or 'empty response'})",
            }

        if scheme in ("socks5", "socks5h"):
            methods = b"\x00\x02" if has_auth else b"\x00"
            sock.sendall(b"\x05" + bytes([len(methods)]) + methods)
            sel = _recv_exact(sock, 2)
            if sel[0] != 0x05:
                raise ValueError(f"Unexpected SOCKS5 version byte: 0x{sel[0]:02x}")
            if sel[1] == 0xFF:
                return {
                    "ok": False,
                    "scheme": scheme,
                    "connect_ms": connect_ms,
                    "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                    "target": target,
                    "detail": "SOCKS5 proxy rejected authentication methods (credentials may be required)",
                }
            if sel[1] == 0x02:
                u_b = username.encode("utf-8")
                p_b = password.encode("utf-8")
                sock.sendall(b"\x01" + bytes([len(u_b)]) + u_b + bytes([len(p_b)]) + p_b)
                auth_rep = _recv_exact(sock, 2)
                if auth_rep[1] != 0x00:
                    return {
                        "ok": False,
                        "scheme": scheme,
                        "connect_ms": connect_ms,
                        "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                        "target": target,
                        "detail": "SOCKS5 authentication failed (invalid username or password)",
                    }
            elif sel[1] != 0x00:
                return {
                    "ok": False,
                    "scheme": scheme,
                    "connect_ms": connect_ms,
                    "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                    "target": target,
                    "detail": f"SOCKS5 proxy selected unsupported auth method 0x{sel[1]:02x}",
                }
            dom = target_host.encode("idna")
            sock.sendall(b"\x05\x01\x00\x03" + bytes([len(dom)]) + dom + struct.pack("!H", target_port))
            rep_head = _recv_exact(sock, 4)
            latency_ms = round((time.monotonic() - t0) * 1000, 1)
            if rep_head[1] == 0x00:
                return {
                    "ok": True,
                    "scheme": scheme,
                    "connect_ms": connect_ms,
                    "latency_ms": latency_ms,
                    "target": target,
                    "detail": "SOCKS5 handshake" + (" + auth" if has_auth else "") + " + CONNECT succeeded",
                }
            reason = _SOCKS5_ERRORS.get(rep_head[1], f"error code 0x{rep_head[1]:02x}")
            return {
                "ok": False,
                "scheme": scheme,
                "connect_ms": connect_ms,
                "latency_ms": latency_ms,
                "target": target,
                "detail": f"SOCKS5 CONNECT failed: {reason}",
            }

        # socks4 (unauthenticated)
        if has_auth:
            return {
                "ok": False,
                "scheme": scheme,
                "connect_ms": connect_ms,
                "detail": "SOCKS4 does not support username/password authentication.",
            }
        dom = target_host.encode("idna")
        pkt = b"\x04\x01" + struct.pack("!H", target_port) + b"\x00\x00\x00\x01\x00" + dom + b"\x00"
        sock.sendall(pkt)
        rep = _recv_exact(sock, 8)
        latency_ms = round((time.monotonic() - t0) * 1000, 1)
        if rep[1] == 0x5A:
            return {
                "ok": True,
                "scheme": scheme,
                "connect_ms": connect_ms,
                "latency_ms": latency_ms,
                "target": target,
                "detail": "SOCKS4 CONNECT succeeded",
            }
        return {
            "ok": False,
            "scheme": scheme,
            "connect_ms": connect_ms,
            "latency_ms": latency_ms,
            "target": target,
            "detail": f"SOCKS4 CONNECT rejected (code 0x{rep[1]:02x})",
        }
    except Exception as e:
        return {
            "ok": False,
            "scheme": scheme,
            "latency_ms": round((time.monotonic() - t0) * 1000, 1),
            "target": target,
            "detail": f"{type(e).__name__}: {e}",
        }
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass


def parse_upstream(url: str) -> dict:
    """Parse and validate an upstream proxy URL."""
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in RELAY_SCHEMES:
        raise ValueError(
            f"Unsupported authenticated proxy scheme {scheme!r}; "
            f"expected one of {sorted(RELAY_SCHEMES)}."
        )
    host = parts.hostname
    try:
        port = parts.port
    except ValueError as e:
        raise ValueError(f"Invalid proxy port: {e}") from e
    if not host or not port:
        raise ValueError("Proxy URL must include host and port (e.g. socks5://user:pass@host:1080).")
    username = unquote(parts.username) if parts.username is not None else ""
    password = unquote(parts.password) if parts.password is not None else ""
    local_scheme = "socks5" if scheme in ("socks5", "socks5h") else "http"
    return {
        "scheme": scheme,
        "local_scheme": local_scheme,
        "host": host,
        "port": port,
        "username": username,
        "password": password,
    }


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(BUFFER_SIZE)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError, asyncio.CancelledError):
        pass
    finally:
        try:
            if writer.can_write_eof():
                writer.write_eof()
        except (ConnectionError, OSError, RuntimeError):
            pass


async def _bridge(
    r1: asyncio.StreamReader,
    w1: asyncio.StreamWriter,
    r2: asyncio.StreamReader,
    w2: asyncio.StreamWriter,
) -> None:
    t1 = asyncio.create_task(_pipe(r1, w2))
    t2 = asyncio.create_task(_pipe(r2, w1))
    try:
        await asyncio.gather(t1, t2, return_exceptions=True)
    finally:
        for w in (w1, w2):
            try:
                w.close()
            except Exception:
                pass


def _inject_http_proxy_auth(header_block: bytes, auth_header: bytes, force_close: bool) -> bytes:
    lines = header_block.split(b"\r\n")
    if not lines:
        return header_block
    out = [lines[0]]
    for ln in lines[1:]:
        low = ln.lower()
        if low.startswith(b"proxy-authorization:"):
            continue
        if force_close and (low.startswith(b"proxy-connection:") or low.startswith(b"connection:")):
            continue
        out.append(ln)
    out.append(auth_header)
    if force_close:
        out.append(b"Proxy-Connection: close")
        out.append(b"Connection: close")
    return b"\r\n".join(out) + b"\r\n\r\n"


async def _handle_http_client(
    client_r: asyncio.StreamReader,
    client_w: asyncio.StreamWriter,
    cfg: dict,
    auth_header: bytes,
    ssl_ctx: ssl.SSLContext | None,
) -> None:
    up_w: asyncio.StreamWriter | None = None
    try:
        try:
            head_raw = await asyncio.wait_for(client_r.readuntil(b"\r\n\r\n"), timeout=15)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            return
        header_block = head_raw[:-4]
        first_line = header_block.split(b"\r\n", 1)[0]
        is_connect = first_line.upper().startswith(b"CONNECT ")

        up_r, up_w = await asyncio.wait_for(
            asyncio.open_connection(cfg["host"], cfg["port"], ssl=ssl_ctx),
            timeout=15,
        )
        rewritten = _inject_http_proxy_auth(header_block, auth_header, force_close=not is_connect)
        up_w.write(rewritten)
        await up_w.drain()
        await _bridge(client_r, client_w, up_r, up_w)
    except Exception:
        try:
            client_w.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            await client_w.drain()
        except Exception:
            pass
    finally:
        for w in (client_w, up_w):
            if w is not None:
                try:
                    w.close()
                except Exception:
                    pass


async def _handle_socks5_client(
    client_r: asyncio.StreamReader,
    client_w: asyncio.StreamWriter,
    cfg: dict,
) -> None:
    up_w: asyncio.StreamWriter | None = None
    try:
        # 1. Local unauthenticated SOCKS5 greeting from Chromium
        greeting = await asyncio.wait_for(client_r.readexactly(2), timeout=15)
        if greeting[0] != 0x05:
            return
        nmethods = greeting[1]
        if nmethods:
            await asyncio.wait_for(client_r.readexactly(nmethods), timeout=15)
        client_w.write(b"\x05\x00")
        await client_w.drain()

        # 2. Read Chromium's SOCKS5 request header + target address + port
        req_head = await asyncio.wait_for(client_r.readexactly(4), timeout=15)
        if req_head[0] != 0x05:
            return
        atyp = req_head[3]
        if atyp == 0x01:  # IPv4
            addr_raw = await asyncio.wait_for(client_r.readexactly(4), timeout=15)
        elif atyp == 0x03:  # Domain name (remote DNS)
            ln_b = await asyncio.wait_for(client_r.readexactly(1), timeout=15)
            addr_raw = ln_b + await asyncio.wait_for(client_r.readexactly(ln_b[0]), timeout=15)
        elif atyp == 0x04:  # IPv6
            addr_raw = await asyncio.wait_for(client_r.readexactly(16), timeout=15)
        else:
            client_w.write(b"\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_w.drain()
            return
        port_raw = await asyncio.wait_for(client_r.readexactly(2), timeout=15)
        full_request = req_head + addr_raw + port_raw

        # 3. Connect & authenticate to upstream SOCKS5 proxy
        up_r, up_w = await asyncio.wait_for(
            asyncio.open_connection(cfg["host"], cfg["port"]),
            timeout=15,
        )
        u_bytes = cfg["username"].encode("utf-8")
        p_bytes = cfg["password"].encode("utf-8")
        if len(u_bytes) > 255 or len(p_bytes) > 255:
            raise ValueError("SOCKS5 username/password exceeds 255 bytes.")

        up_w.write(b"\x05\x02\x00\x02")
        await up_w.drain()
        sel = await asyncio.wait_for(up_r.readexactly(2), timeout=15)
        if sel[0] != 0x05 or sel[1] == 0xFF:
            client_w.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_w.drain()
            return
        if sel[1] == 0x02:
            # RFC 1929 Username/Password sub-negotiation
            up_w.write(b"\x01" + bytes([len(u_bytes)]) + u_bytes + bytes([len(p_bytes)]) + p_bytes)
            await up_w.drain()
            auth_rep = await asyncio.wait_for(up_r.readexactly(2), timeout=15)
            if len(auth_rep) != 2 or auth_rep[1] != 0x00:
                client_w.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
                await client_w.drain()
                return
        elif sel[1] != 0x00:
            client_w.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_w.drain()
            return

        # 4. Forward Chromium's exact request and bridge streams
        up_w.write(full_request)
        await up_w.drain()
        await _bridge(client_r, client_w, up_r, up_w)
    except Exception:
        try:
            client_w.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
            await client_w.drain()
        except Exception:
            pass
    finally:
        for w in (client_w, up_w):
            if w is not None:
                try:
                    w.close()
                except Exception:
                    pass


async def start_relay_server(upstream_url: str, port: int = 0) -> tuple[asyncio.base_events.Server, dict]:
    """Start an in-process asyncio relay server on 127.0.0.1:<port>."""
    cfg = parse_upstream(upstream_url)
    if cfg["local_scheme"] == "socks5":
        handler = lambda r, w: _handle_socks5_client(r, w, cfg)
    else:
        token = base64.b64encode(f"{cfg['username']}:{cfg['password']}".encode("utf-8"))
        auth_header = b"Proxy-Authorization: Basic " + token
        ssl_ctx = ssl.create_default_context() if cfg["scheme"] == "https" else None
        handler = lambda r, w: _handle_http_client(r, w, cfg, auth_header, ssl_ctx)

    server = await asyncio.start_server(handler, host="127.0.0.1", port=port)
    bound_port = server.sockets[0].getsockname()[1]
    info = {
        "port": bound_port,
        "scheme": cfg["local_scheme"],
        "local_proxy": f"{cfg['local_scheme']}://127.0.0.1:{bound_port}",
    }
    return server, info


async def _run_daemon(upstream_url: str) -> None:
    server, info = await start_relay_server(upstream_url, port=0)
    sys.stdout.write(json.dumps(info) + "\n")
    sys.stdout.flush()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except (NotImplementedError, RuntimeError):
                pass

    async with server:
        await stop_event.wait()


def main() -> None:
    raw = sys.stdin.readline()
    if not raw:
        sys.exit("proxy_relay: expected JSON config on stdin")
    try:
        payload = json.loads(raw)
        upstream = payload["upstream"]
        parse_upstream(upstream)
    except Exception as e:
        sys.exit(f"proxy_relay: invalid config: {e}")
    try:
        asyncio.run(_run_daemon(upstream))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
