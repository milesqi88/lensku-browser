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
import ssl
import sys
from urllib.parse import unquote, urlsplit

RELAY_SCHEMES = frozenset({"http", "https", "socks5", "socks5h"})
BUFFER_SIZE = 65536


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
